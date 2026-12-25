"""Preventive maintenance (version 3 plan, M1-M3; generator spec Part 29.8).

Schedules are files, one per engine family or model: modules/<module>/maintenance/<id>.json

    {"id": "perkins-1100", "title": "Perkins 1100 series: maintenance schedule",
     "match": [{"engine_brand": "perkins", "engine_model": "1104"}],
     "source": "Operation and Maintenance Manual SEBU8311, pages 52-53",
     "policy": false,
     "tasks": [{"id": "oil-change", "item": "Engine oil and oil filter", "operation": "replace",
                "hours": 500, "months": 12, "days": null, "materials": "...", "procedure": "...",
                "safety": "...", "page": 52}]}

Every interval comes from the maker's document (scripts/extract_maintenance.py copies it; nothing
is invented). "policy": true marks the client's own policy, never shown as the maker's
requirement. A schedule is NEEDS REVIEW until a person approves it on /admin/maintenance (the same
review table as the component records). The due list is worked out when it is asked for, from
the generator's running hours and its service log: "whichever comes first" of hours and months.
"""

import datetime
import functools
import json
import re

from . import db, i18n, modules

OPERATIONS = ("inspect", "check", "clean", "drain", "adjust", "test", "replace", "lubricate", "service")
SOON_HOURS = 50     # "due soon" within this many running hours ...
SOON_DAYS = 14      # ... or this many days


def _norm(text):
    return re.sub(r"[^a-z0-9]+", "", str(text or "").lower())


def record_fits(match, record):
    """Does a machine's record fit a "match" list ([{field: text}, ...], any alternative, every
    field of it contained in the record's value; spaces, dashes and capitals ignored)?"""
    values = {k: _norm(v.get("value") if isinstance(v, dict) else v) for k, v in (record or {}).items()}
    return any(alt and all(_norm(t) and _norm(t) in values.get(f, "") for f, t in alt.items())
               for alt in match or [])


@functools.lru_cache(maxsize=64)
def _read(path, mtime):  # mtime in the key: an edited file is read again
    return json.loads(open(path, encoding="utf-8").read())


def schedules(module):
    """Every schedule of a module, with its review status (needs_review / verified / rejected)."""
    from . import knowledge  # here: knowledge imports much of the app
    folder = modules.MODULES_DIR / module / "maintenance"
    if not folder.exists():
        return []
    reviews = db.component_reviews(module)
    out = []
    for f in sorted(folder.glob("*.json")):
        # A deep copy: ids are added below, the cached file data must stay as read (its fingerprint
        # decides whether an approval still holds).
        s = json.loads(json.dumps(_read(str(f), f.stat().st_mtime)))
        s.setdefault("id", f.stem)
        h = knowledge.record_hash(s)
        rev = reviews.get(f"maintenance:{s['id']}")
        s["status"] = rev["status"] if rev and rev["content_hash"] == h else "needs_review"
        s["hash"], s["review"] = h, rev
        # Task ids: from item and operation; the same item twice (V-belts daily and every 500 h)
        # gets its interval added, so logging one never marks the other as done.
        slug = lambda text: re.sub(r"[^a-z0-9]+", "-", str(text).lower()).strip("-")
        seen = set()
        for i, t in enumerate(s.get("tasks", [])):
            if not t.get("id"):
                base = slug(f"{t.get('item', '')} {t.get('operation', '')}") or str(i)
                if base in seen:
                    base += "-" + (slug(t.get("interval_text", "")) or
                                   slug(f"{t.get('hours') or ''}h {t.get('months') or ''}m {t.get('days') or ''}d"))
                if base in seen:
                    base += f"-{i}"
                t["id"] = base
            seen.add(t["id"])
        out.append(s)
    return out


def schedules_for(module, record):
    """The schedules (not rejected) that fit a machine's record."""
    return [s for s in schedules(module) if s["status"] != "rejected" and record_fits(s.get("match"), record)]


def _date(text):
    try:
        return datetime.date.fromisoformat(str(text)[:10])
    except ValueError:
        return None


def _add_months(d, months):
    m = d.month - 1 + int(round(float(months)))
    y, m = d.year + m // 12, m % 12 + 1
    days = [31, 29 if y % 4 == 0 and (y % 100 or y % 400 == 0) else 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31]
    return datetime.date(y, m, min(d.day, days[m - 1]))


def running_hours(record):
    """The hour reading of a machine's record as a number ("1,250 h (12 March)" -> 1250), or None."""
    text = str((record.get("running_hours") or {}).get("value") or "")
    value = i18n.number(text)
    return i18n.number(text.split()[0]) if value is None and text.strip() else value


def due_list(module, unit, today=None):
    """Every task of the machine's schedules with its next due and status:
    overdue / soon / ok / never (no service of it recorded yet: the due date is unknown) /
    unknown (done before, but the hour reading needed to count is missing)."""
    today = today or datetime.date.today()
    record = unit["record"]
    hours_now = running_hours(record)
    services = db.list_services(module, unit["unit_id"])  # newest first
    out = []
    for s in schedules_for(module, record):
        for t in s.get("tasks", []):
            key = f"{s['id']}/{t['id']}"
            last = next((v for v in services if key in v["tasks"]), None)
            item = {"schedule": s["id"], "schedule_title": s.get("title", s["id"]), "policy": bool(s.get("policy")),
                    "schedule_status": s["status"], "task": key, "item": t.get("item", ""),
                    "operation": t.get("operation", ""), "operation_text": t.get("operation_text", ""),
                    "hours": t.get("hours"), "months": t.get("months"),
                    "days": t.get("days"), "interval_text": t.get("interval_text", ""),
                    "materials": t.get("materials", ""), "procedure": t.get("procedure", ""),
                    "safety": t.get("safety", ""), "page": t.get("page"), "source": s.get("source", ""),
                    "last_date": last["date"] if last else "", "last_hours": last["hours"] if last else None,
                    "next_hours": None, "next_date": "", "status": "never"}
            if not (t.get("hours") or t.get("months") or t.get("days")):
                item["status"] = "as_needed"  # "When required": no interval to be late for
            elif last:
                states = []
                if t.get("hours") and last["hours"] is not None:
                    item["next_hours"] = last["hours"] + float(t["hours"])
                    if hours_now is not None:
                        left = item["next_hours"] - hours_now
                        states.append("overdue" if left <= 0 else "soon" if left <= SOON_HOURS else "ok")
                if (t.get("months") or t.get("days")) and _date(last["date"]):
                    nd = (_add_months(_date(last["date"]), t["months"]) if t.get("months")
                          else _date(last["date"]) + datetime.timedelta(days=float(t["days"])))
                    item["next_date"] = nd.isoformat()
                    left = (nd - today).days
                    states.append("overdue" if left <= 0 else "soon" if left <= SOON_DAYS else "ok")
                # Whichever comes first: the worst of the two. Nothing to count with (an hours-only
                # task whose service, or the generator's record, has no hour reading): unknown, never
                # "OK" (scan of 16 Dec: it showed OK forever).
                item["status"] = next((x for x in ("overdue", "soon", "ok") if x in states), "unknown")
            out.append(item)
    order = {"overdue": 0, "soon": 1, "never": 2, "unknown": 3, "ok": 4, "as_needed": 5}
    return sorted(out, key=lambda x: (order[x["status"]], x["item"]))


def summary(module, unit):
    """Counts for a machine's card: {"overdue", "soon", "never", "unknown", "tasks", "schedules"}."""
    items = due_list(module, unit)
    return {"overdue": sum(i["status"] == "overdue" for i in items),
            "soon": sum(i["status"] == "soon" for i in items),
            "never": sum(i["status"] == "never" for i in items),
            "unknown": sum(i["status"] == "unknown" for i in items),
            "tasks": len(items), "schedules": len({i["schedule"] for i in items})}
