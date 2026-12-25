"""The websites the AI may search (its last resort), per kind of equipment, and the admin page
/admin/sites to add or remove some. The AI never searches the open internet: only these sites, and
with an empty list it does not search at all.

The list a module starts with is in its module.json ("internet_sites"; elevator: INTERNET_SITES in
app/config.py or .env). The admin's changes are kept in the database.
"""

import re
import socket
from datetime import datetime, timezone
from urllib.parse import urlsplit

from fastapi import APIRouter, Depends, Form
from fastapi.responses import HTMLResponse, RedirectResponse

from . import admin_ui, config, db, modules
from .accounts import check_admin, log
from .admin_ui import e as _e
from .i18n import t

router = APIRouter()
MOST = 40


def starting(module_id):
    return list(modules.get(module_id).get("internet_sites") or config.INTERNET_SITES)


def changes(module_id):
    """{site: {"state": "added" | "removed", "by", "at"}}"""
    with db.connect() as c:
        return {r["site"]: dict(r) for r in c.execute("SELECT * FROM internet_sites WHERE module = ? ORDER BY at", (module_id,))}


def allowed(module_id):
    """The websites the AI may search for this kind of equipment."""
    module_id = module_id or modules.DEFAULT
    changed, first = changes(module_id), starting(module_id)
    return ([s for s in first if changed.get(s, {}).get("state") != "removed"]
            + [s for s, c in changed.items() if c["state"] == "added" and s not in first])


def clean(text):
    """"https://www.kone.com/en/" -> "kone.com"; "" when it is not a website address."""
    text = text.strip().lower()
    try:
        host = (urlsplit(text if "://" in text else "//" + text).hostname or "").removeprefix("www.").rstrip(".")
        host = host.encode("idna").decode("ascii")
    except ValueError:  # (also UnicodeError)
        return ""
    return host if len(host) < 200 and re.fullmatch(r"([a-z0-9]([a-z0-9-]*[a-z0-9])?\.)+[a-z][a-z0-9-]*[a-z0-9]", host) else ""


def blocked_in(message):
    """The websites an error of the AI service names as closed to its search. One such site makes the
    whole search fail."""
    m = re.search(r"not accessible to our user agent: \[(.*?)\]", message)
    return re.findall(r"'([^']+)'", m[1]) if m else []


def _exists(site):
    for host in (site, "www." + site):
        try:
            socket.getaddrinfo(host, 443)
            return True
        except OSError:
            pass
    return False


def _set(module_id, site, state, user):
    with db.connect() as c:
        c.execute("DELETE FROM internet_sites WHERE module = ? AND site = ?", (module_id, site))
        if state:
            c.execute("INSERT INTO internet_sites (module, site, state, by, at) VALUES (?, ?, ?, ?, ?)",
                      (module_id, site, state, user["name"], datetime.now(timezone.utc).isoformat(timespec="seconds")))


@router.get("/admin/sites", response_class=HTMLResponse)
def sites_page(done: str = "", me=Depends(check_admin)):
    return _show(done={"added": t("যোগ হয়েছে", "Added"), "removed": t("সরানো হয়েছে", "Removed")}.get(done, ""))


def _show(error="", at="", typed="", done=""):
    body = "" if config.INTERNET_SEARCH else admin_ui.note(t(
        "ইন্টারনেটে খোঁজা এখন পুরোপুরি বন্ধ (.env ফাইলে INTERNET_SEARCH=0)।", "Searching the internet is switched off completely (INTERNET_SEARCH=0 in the .env file)."), "warn")
    for m in modules.all_modules():
        mid, changed, now = m["id"], changes(m["id"]), allowed(m["id"])
        rows = ""
        for s in now:
            mine = changed.get(s)
            rows += (f'<li><a href="https://{_e(s)}" target="_blank" rel="noopener">{_e(s)}</a>'
                     + (f'<small>{t("যোগ করেছেন", "added by")} {_e(mine["by"])}</small>' if mine else "")
                     + admin_ui.button("/admin/sites/remove", t("সরান", "Remove"), "danger", t(f"{s} সরাবেন? AI আর সেখানে খুঁজবে না।", f"Remove {s}? The AI will not search it any more."), module=mid, site=s) + "</li>")
        gone = [s for s, c in changed.items() if c["state"] == "removed" and s in starting(mid)]
        back = "".join(f'<li><span>{_e(s)}</span>' + admin_ui.button("/admin/sites", t("ফিরিয়ে আনুন", "Put back"), module=mid, site=s) + "</li>" for s in gone)
        body += (f'<div class="card" id="{_e(mid)}"><h3>{_e(m.get("icon", ""))} {_e(modules.local(m, "name", mid))} <span class="meta">({len(now)})</span></h3>'
                 + (admin_ui.note(error, "bad") if error and at == mid else "")
                 + (f'<ul class="sites">{rows}</ul>' if rows else admin_ui.note(t("কোনো ওয়েবসাইট নেই, তাই AI ইন্টারনেটে খুঁজবে না।", "No websites, so the AI does not search the internet."), "warn"))
                 + (f'<details class="fold"><summary>{t("সরানো হয়েছে", "Removed")} ({len(gone)})</summary><ul class="sites">{back}</ul></details>' if gone else "")
                 + f"""<form class="search add" method="post" action="/admin/sites"><input type="hidden" name="module" value="{_e(mid)}">
<input name="site" required maxlength="300" placeholder="kone.com" value="{_e(typed) if at == mid else ''}" autocapitalize="none" autocomplete="off" spellcheck="false" inputmode="url" aria-label="{t('নতুন ওয়েবসাইট', 'New website')}">
<button class="go" data-wait="{t('দেখা হচ্ছে…', 'Checking…')}">{admin_ui.icon('plus')}{t('যোগ করুন', 'Add')}</button></form></div>""")
    return admin_ui.page(t("ওয়েবসাইট", "Websites"), body, "sites", done=done, intro=t(
        "ম্যানুয়াল ও নিজের জ্ঞানে উত্তর না পেলে AI শুধু এই ওয়েবসাইটগুলোতে খুঁজতে পারে, পুরো ইন্টারনেটে কখনো নয়।",
        "When the manuals and its own knowledge have no answer, the AI may search only these websites, never the open internet."))


@router.post("/admin/sites", response_class=HTMLResponse)
def site_add(module: str = Form(...), site: str = Form(...), me=Depends(check_admin)):
    if module not in {m["id"] for m in modules.all_modules()}:
        return _show()
    name, now = clean(site), allowed(module)
    if not name:
        return _show(t("ওয়েবসাইটের ঠিকানা লিখুন, যেমন kone.com", "Enter the address of a website, for example kone.com"), module, site)
    if name in now:
        return _show(t(f"{name} আগে থেকেই আছে।", f"{name} is already in the list."), module)
    if len(now) >= MOST:
        return _show(t(f"সর্বোচ্চ {MOST}টি ওয়েবসাইট।", f"At most {MOST} websites."), module, site)
    from . import ai  # here: ai uses this module too
    if not config.MOCK_AI and not _exists(name):
        return _show(t(f"{name} নামে কোনো ওয়েবসাইট পাওয়া যায়নি। বানান দেখুন।", f"No website called {name} was found. Check the spelling."), module, site)
    try:
        if ai.site_blocked(name):
            return _show(t(f"{name} AI-কে খুঁজতে দেয় না, তাই এটি যোগ করা যায় না।", f"{name} does not let the AI search it, so it cannot be added."), module, site)
    except ai.AIError as x:
        return _show(_e(x), module, site)
    _set(module, name, "" if name in starting(module) else "added", me)
    log(me, "website added", f"{module}: {name}")
    return RedirectResponse("/admin/sites?done=added", status_code=303)


@router.post("/admin/sites/remove")
def site_remove(module: str = Form(...), site: str = Form(...), me=Depends(check_admin)):
    if site in allowed(module):
        _set(module, site, "removed" if site in starting(module) else "", me)
        log(me, "website removed", f"{module}: {site}")
    return RedirectResponse("/admin/sites?done=removed", status_code=303)
