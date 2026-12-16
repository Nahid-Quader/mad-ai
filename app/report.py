"""The case report (version 3 plan, G9; generator spec Part 20.3 and 24).

A printable page made from what the case recorded, without an AI call: the machine and its
record, the complaint, the problem tree with every cause's status, the checks, readings and test
results in order, the repair steps, what is still open, missing information and the manual pages
that were read. Suspected causes are never shown as confirmed. The phone's "Print → Save as PDF"
turns it into a PDF (no PDF library, and Bangla shows correctly).
"""

import html

from . import db, engine, manuals, modules

_e = lambda v: html.escape(str(v or ""))  # noqa: E731

_STATUS_GROUPS = [
    ("Confirmed by tests", ("confirmed",)),
    ("Suspected (supported by evidence, not confirmed)", ("suspected",)),
    ("Eliminated or less likely", ("ruled_out", "less_likely")),
    ("Not checked yet (remaining possibilities)", ("open",)),
]


def _manual_pages(case_id):
    """{manual file: [pages]} the AI really opened in this case."""
    pages = {}
    for m in db.get_messages(case_id):
        if m["role"] != "assistant":
            continue
        for b in m["api_content"]:
            if isinstance(b, dict) and b.get("type") == "tool_use" and b.get("name") == "read_pages":
                inp = b.get("input") or {}
                pages.setdefault(inp.get("manual", "?"), set()).update(inp.get("pages") or [])
    return {k: sorted(v) for k, v in pages.items()}


def case_report(case):
    """The report as a whole HTML page."""
    state = db.get_state(case["id"]) or {"tree": [], "fault_code": "", "stage": "", "workflow": ""}
    mod = modules.get(case.get("module"))
    fb = db.get_feedback(case["id"]) or {}
    statuses = {s["value"]: s["label"] for s in mod.get("case_statuses", [])}
    fixed_label = {"yes": "Solved", "partly": "Partly solved", "no": "Not solved"}
    if fb.get("status"):
        status = statuses.get(fb["status"], fb["status"])
    elif fb.get("fixed"):
        status = fixed_label.get(fb["fixed"], fb["fixed"])
    else:
        status = "Open" if case["status"] == "open" else "Closed, no feedback yet"
    if fb.get("status"):  # the module's own status decides (resolved but not tested stays a closure)
        fixed_of = {x["value"]: x.get("fixed", "no") for x in mod.get("case_statuses", [])}
        unresolved = fixed_of.get(fb["status"], "no") != "yes"
    else:
        unresolved = fb.get("fixed") in ("no", "partly") or not fb
    title = "Unresolved problem report" if unresolved else "Closure report"
    if not unresolved and fb.get("verified") == "no":
        title += " (repair not tested afterwards)"

    rows = [("Case", case["id"]), ("Date", case["created_at"][:10]), ("Project", case.get("site")),
            ("Technician", case.get("technician")), ("Equipment type", mod.get("name_en", mod["id"])),
            ("Status", status)]
    if fb.get("verified"):
        rows.append(("Tested after the repair", "Yes" if fb["verified"] == "yes" else "No (not verified)"))
    if state.get("fault_code"):
        rows.append(("Alarm / fault code", state["fault_code"]))

    # The machine: its record (generators), or the equipment name.
    machine = [("Equipment", case["equipment_name"])]
    unit = db.get_unit(case.get("module"), case["unit_id"]) if case.get("unit_id") else None
    if unit:
        labels = modules.field_labels(case.get("module"))
        machine = [((mod.get("units") or {}).get("label", "Machine"), unit["unit_id"]
                    + (f" ({unit['name']})" if unit["name"] else ""))]
        machine += [(labels.get(k, k), v["value"] + ("" if v.get("source") == "form" else " (technician report)"))
                    for k, v in unit["record"].items()]

    evidence = db.list_evidence(case["id"])
    first = next((e["text"] for e in evidence if e["kind"] == "message"), "")
    checks = [e for e in evidence if e["kind"] in ("answer", "recorded", "message")]
    done = [e["text"].rsplit(" → ", 1)[0] for e in evidence if e["kind"] == "answer"
            and e["text"].endswith((engine.ANSWER_TEXT["done"], engine.ANSWER_TEXT_EN["done"]))]
    gaps = [e["text"] for e in evidence if e["kind"] == "gap"]
    internet = [e["text"] for e in evidence if e["kind"] == "internet"]

    def table(pairs):
        return "<table>" + "".join(f"<tr><th>{_e(k)}</th><td>{_e(v)}</td></tr>" for k, v in pairs if v) + "</table>"

    tree_html = ""
    for label, sts in _STATUS_GROUPS:
        items = [c for c in state["tree"] if c.get("status", "open") in sts]
        if items:
            tree_html += f"<h3>{_e(label)}</h3><ul>" + "".join(
                f"<li>{_e(c['cause'])}<br><span class=small>Check: {_e(c.get('check'))}</span></li>"
                for c in items) + "</ul>"
    refs = _manual_pages(case["id"])
    summary = (case.get("summary") or "").replace("**", "")
    parts = [
        f"<h1>MAD AI · {_e(title)}</h1>", table(rows),
        "<h2>Machine</h2>", table(machine),
        "<h2>Original complaint</h2>", f"<p>{_e(first) or '-'}</p>",
        "<h2>Problem tree</h2>", tree_html or "<p>No problem tree.</p>",
        "<h2>Checks, readings and test results (in order)</h2>",
        "<ol>" + "".join(f"<li><span class=small>[{_e(e['stage'])}]</span> {_e(e['text'])}</li>" for e in checks) + "</ol>",
        "<h2>Repair and actions done</h2>",
        ("<ul>" + "".join(f"<li>{_e(d)}</li>" for d in done) + "</ul>") if done else "<p>None recorded.</p>",
    ]
    if fb:
        parts += ["<h2>Technician's conclusion</h2>",
                  table([("Real cause (technician)", fb.get("real_cause")), ("Comments", fb.get("comments"))])
                  or "<p>-</p>"]
    if gaps:
        parts += ["<h2>Missing information</h2><ul>" + "".join(f"<li>{_e(g)}</li>" for g in gaps) + "</ul>"]
    if internet:
        parts += ["<h2>Internet findings (unverified)</h2><ul>"
                  + "".join(f"<li>{_e(t[:600])}</li>" for t in internet) + "</ul>"]
    if refs:
        parts += ["<h2>Technical references (manual pages read)</h2><ul>"
                  + "".join(f"<li>{_e(f)}: pages {_e(', '.join(map(str, p)))}</li>" for f, p in refs.items()) + "</ul>"]
    if summary:
        parts += ["<h2>Summary</h2>", f"<pre>{_e(summary)}</pre>"]
    parts += ["<p class=small>Made by MAD AI from the case record. Measured results, the technician's "
              "statements and suspected causes are listed apart; a suspected cause is not a confirmed "
              "root cause.</p>"]
    return f"""<!doctype html><html><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width"><title>MAD AI report {_e(case['id'])}</title>
<style>body{{font-family:system-ui,'Noto Sans Bengali',sans-serif;margin:16px;max-width:820px;color:#1f2a35}}
h1{{font-size:20px}} h2{{font-size:16px;border-bottom:1px solid #ccd;margin-top:22px}} h3{{font-size:14px;margin:10px 0 4px}}
table{{border-collapse:collapse;width:100%;font-size:14px}} th,td{{border:1px solid #d5dce3;padding:4px 6px;text-align:left;vertical-align:top}}
th{{width:34%;background:#f4f6f8}} .small{{color:#6b7580;font-size:12px}} pre{{white-space:pre-wrap;font-family:inherit}}
.noprint{{margin:8px 0}} @media print{{.noprint{{display:none}}}}</style></head><body>
<p class="noprint"><button onclick="window.print()">🖨 Print / Save as PDF</button>
<button onclick="window.close()">✕ বন্ধ করুন (Close)</button></p>
<p class="noprint small">PDF: Print → Save as PDF (Android), or Share → Print → Share → Save to Files (iPhone).</p>
{"".join(parts)}</body></html>"""

