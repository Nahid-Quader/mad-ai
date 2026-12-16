"""MAD AI prototype web server."""

import base64
import csv
import io
import json
import secrets
import tempfile
import time
import zipfile
from pathlib import Path

from fastapi import Depends, FastAPI, File, Form, Header, HTTPException, UploadFile
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse, HTMLResponse, Response, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from . import ai, config, db, engine, knowledge, maintenance, manuals, merge, modules, report

app = FastAPI(title="MAD AI prototype")
db.init()
for _warning in knowledge.load_workflows():  # new workflow files become new versions
    print(f"WORKFLOW WARNING: {_warning}")
knowledge.load_manual_knowledge()  # each manual's parts and problem rows into the knowledge tables
knowledge.load_starter_trees()  # checked starter trees for faults that have no tree yet

STATIC = config.ROOT / "static"
app.mount("/static", StaticFiles(directory=STATIC), name="static")


def check_access(x_access_code: str = Header(default="")):
    if config.ACCESS_CODE and not secrets.compare_digest(x_access_code, config.ACCESS_CODE):
        raise HTTPException(401, "access code required")


def _open_case(case_id):
    case = db.get_case(case_id)
    if not case:
        raise HTTPException(404, "case not found")
    return case


@app.get("/")
def index():
    return FileResponse(STATIC / "index.html")


@app.get("/api/config")
def public_config():
    return {"access_code_required": bool(config.ACCESS_CODE), "mock": config.MOCK_AI,
            "practice": config.PRACTICE, "emergency_number": config.EMERGENCY_NUMBER}


@app.get("/api/modules", dependencies=[Depends(check_access)])
def module_list():
    """The modules for the start screen (Elevator, Generator, ...), in menu order: only those
    that have equipment to choose."""
    have = {e["module"] for e in manuals.list_equipment()}
    return [modules.public(m["id"]) for m in modules.all_modules() if m["id"] in have]


@app.get("/api/equipment", dependencies=[Depends(check_access)])
def equipment(module: str = ""):
    # Part manuals (G7: a controller's, an AVR's, ...) are not chosen on the start screen: a
    # generator case uses those that fit its record.
    return [e for e in manuals.list_equipment()
            if (not module or e["module"] == module) and not e.get("component")]


@app.get("/api/projects", dependencies=[Depends(check_access)])
def projects(module: str = ""):
    """Project names used before, for the suggestions on the start screen: only the chosen
    module's (Nahid, 16 Dec: a generator project must not suggest lift projects)."""
    return db.list_projects(module or None)


@app.get("/api/history", dependencies=[Depends(check_access)])
def history(project: str = "", module: str = ""):
    """Earlier cases (open or finished), newest first, optionally of one project; only the
    chosen module's cases when a module is given."""
    return db.list_cases_brief(project, module=module or None)


@app.get("/api/units", dependencies=[Depends(check_access)])
def unit_list(module: str, project: str = ""):
    """The machines (generators by Product Number) of a module, optionally of one project, each
    with its maintenance counts (M4: overdue / due soon) for the card."""
    return [dict(u, maintenance=maintenance.summary(module, u)) for u in db.list_units(module, project)]


# {unit_id:path}: a Product Number may contain "/" (HEMS/G/01); a plain {unit_id} gave "not found".
@app.get("/api/units/{module}/{unit_id:path}/maintenance", dependencies=[Depends(check_access)])
def unit_maintenance(module: str, unit_id: str):
    """M3: a machine's due list (from its schedules and service log) and its service history."""
    unit = db.get_unit(module, unit_id)
    if not unit:
        raise HTTPException(404, "not found")
    fits = maintenance.schedules_for(module, unit["record"])
    return {"due": maintenance.due_list(module, unit), "services": db.list_services(module, unit_id),
            "schedules": [{k: x.get(k) for k in ("id", "title", "status", "policy", "source")} for x in fits],
            "running_hours": (unit["record"].get("running_hours") or {}).get("value", "")}


class ServiceIn(BaseModel):
    date: str
    hours: str = ""
    tasks: list[str] = []
    parts: str = ""
    technician: str = ""
    notes: str = ""


@app.post("/api/units/{module}/{unit_id:path}/service", dependencies=[Depends(check_access)])
def unit_service(module: str, unit_id: str, body: ServiceIn):
    """M2: log a service (tasks done, running hours, parts). The record's running hours follow."""
    unit = db.get_unit(module, unit_id)
    if not unit:
        raise HTTPException(404, "not found")
    if not maintenance._date(body.date):
        raise HTTPException(400, "তারিখ দিন। (Enter the date.)")
    hours = maintenance._number(body.hours) if body.hours.strip() else None
    if body.hours.strip() and hours is None:
        raise HTTPException(400, "Running hours একটি সংখ্যা দিন। (Enter a number.)")
    if not body.tasks and not body.notes.strip() and not body.parts.strip():
        raise HTTPException(400, "কী কাজ হয়েছে বাছুন বা লিখুন। (Choose or write what was done.)")
    db.add_service(module, unit_id, body.date[:10], hours, body.tasks[:100], body.parts.strip(),
                   body.technician.strip(), body.notes.strip())
    now = maintenance._number((unit["record"].get("running_hours") or {}).get("value"))
    if hours is not None and (now is None or hours >= now):
        db.save_unit(module, unit_id, values={"running_hours": f"{hours:g}"}, source="form")
    return unit_maintenance(module, unit_id)


@app.get("/api/units/{module}/{unit_id:path}", dependencies=[Depends(check_access)])
def unit_get(module: str, unit_id: str):
    unit = db.get_unit(module, unit_id)
    if not unit:
        raise HTTPException(404, "not found")
    return unit


class UnitIn(BaseModel):
    module: str
    unit_id: str
    project: str = ""
    name: str = ""
    values: dict[str, str] = {}


@app.post("/api/units", dependencies=[Depends(check_access)])
def unit_save(body: UnitIn):
    """Add a machine or change its record (the form on the start screen)."""
    if not modules.units(body.module):
        raise HTTPException(400, "this module has no numbered machines")
    if not db.unit_key(body.unit_id):
        raise HTTPException(400, "Product Number লিখুন। (Enter the Product Number.)")
    known = set(modules.field_labels(body.module))
    values = {k: v for k, v in body.values.items() if k in known}
    return db.save_unit(body.module, body.unit_id, body.project, body.name.strip(), values, "form")


class NewCase(BaseModel):
    equipment_id: str
    site: str = ""
    technician: str = ""
    unit_id: str = ""
    language: str = "bn"  # G3: "bn" (Bangla, default) or "en" (English)


@app.post("/api/cases", dependencies=[Depends(check_access)])
def new_case(body: NewCase):
    eq = manuals.get_equipment(body.equipment_id)
    if not eq:
        raise HTTPException(400, "unknown equipment")
    if not body.site.strip():
        # The project is how earlier cases are found (client's rule 5; IDs come later).
        raise HTTPException(400, "প্রজেক্টের নাম লিখুন। (Enter the project name.)")
    site = " ".join(body.site.split())[:200]
    unit_id = db.unit_key(body.unit_id)
    units = modules.units(eq["module"])
    if units and units.get("required") and not unit_id:
        raise HTTPException(400, f"{units.get('label_bn', 'Product Number')} বাছুন বা যোগ করুন। "
                                 f"(Choose or add the {units.get('label', 'Product Number')}.)")
    if unit_id and not db.get_unit(eq["module"], unit_id):
        db.save_unit(eq["module"], unit_id, site)  # a new machine: its record is filled later
    case_id = db.create_case(eq["id"], eq["name"], site, body.technician.strip()[:100],
                             eq["module"], unit_id, "en" if body.language == "en" else "bn")
    return {"case_id": case_id}


class LanguageIn(BaseModel):
    language: str


@app.post("/api/cases/{case_id}/language", dependencies=[Depends(check_access)])
def case_language(case_id: str, body: LanguageIn):
    """Switch an open case between Bangla and English (G3): the AI writes in it from the next
    reply on; the conversation so far stays as it was."""
    case = _open_case(case_id)
    lang = "en" if body.language == "en" else "bn"
    if engine.case_lang(case) != lang:
        db.set_case_language(case_id, lang)
        db.add_evidence(case_id, (db.get_state(case_id) or {}).get("stage", "confirm"), "language",
                        f"language -> {lang}")
    return {"language": lang}


@app.get("/api/cases/{case_id}", dependencies=[Depends(check_access)])
def get_case(case_id: str):
    case = _open_case(case_id)
    msgs = [
        {"id": m["id"], "role": m["role"], "text": m["display_text"], "citations": m["citations"],
         "photo_count": m["photo_count"],
         "ask": m["meta"].get("ask"), "stage": m["meta"].get("stage"),
         "ai": m["role"] == "assistant" and not m["local"]}
        for m in db.get_messages(case_id) if not m["hidden"]
    ]
    state = engine.get_state(case)
    return {"case": case, "messages": msgs,
            # an ask on screen waits for a tap; or tap answers wait to be sent (after an error)
            "waiting": state["current"] is not None,
            "retry": bool(state["answers"]) and state["current"] is None}


@app.post("/api/cases/{case_id}/messages", dependencies=[Depends(check_access)])
async def send_message(case_id: str, text: str = Form(""), photos: list[UploadFile] = File(default=[])):
    case = _open_case(case_id)
    if case["status"] != "open":
        raise HTTPException(400, "case is closed")
    text = text.strip()
    if not text and not photos:
        raise HTTPException(400, "empty message")
    if len(photos) > config.MAX_PHOTOS_PER_MESSAGE:
        raise HTTPException(400, f"at most {config.MAX_PHOTOS_PER_MESSAGE} photos per message")

    content = []
    for p in photos:
        data = await p.read()
        if len(data) > config.MAX_PHOTO_BYTES:
            raise HTTPException(400, "photo too large (max 5 MB)")
        media_type = p.content_type if p.content_type in (
            "image/jpeg", "image/png", "image/webp", "image/gif") else None
        if not media_type:
            raise HTTPException(400, "photos must be JPEG, PNG, WebP or GIF")
        content.append({"type": "image", "source": {
            "type": "base64", "media_type": media_type,
            "data": base64.standard_b64encode(data).decode("ascii")}})

    # The engine runs the owner's workflow: topic check (off-topic gets a fixed Bangla line and
    # nothing is stored), state note, AI reply, rule check, evidence. Everything is saved only
    # after the AI answered, so a failed turn can simply be sent again.
    # In a worker thread: the AI answer takes 10-30 s, and run directly here it would freeze the
    # whole app for every other technician until it is done.
    try:
        shown, off_topic = await run_in_threadpool(engine.handle_message, case, text, content)
    except ai.AIError as e:
        raise HTTPException(502, str(e))
    return {"messages": shown, "off_topic": off_topic}


class Answer(BaseModel):
    value: str


@app.post("/api/cases/{case_id}/answer", dependencies=[Depends(check_access)])
def answer(case_id: str, body: Answer):
    """A tap answer (Yes / No / a number / Done / Problem / can't answer) to the ask on screen.
    The app asks the next question itself, or calls the AI when the answer needs it."""
    case = _open_case(case_id)
    if case["status"] != "open":
        raise HTTPException(400, "case is closed")
    try:
        return {"messages": engine.handle_answer(case, body.value)}
    except engine.AnswerError as e:
        raise HTTPException(400, str(e))
    except ai.AIError as e:
        raise HTTPException(502, str(e))


@app.post("/api/cases/{case_id}/escalation", dependencies=[Depends(check_access)])
def escalation(case_id: str):
    """Draft of the English report and support email to the manufacturer (client's stage 11).
    Only a draft: the technician reads, edits and sends it from their own phone."""
    case = _open_case(case_id)
    try:
        return engine.escalation(case)
    except ai.AIError as e:
        raise HTTPException(502, str(e))


@app.post("/api/cases/{case_id}/continue", dependencies=[Depends(check_access)])
def continue_case(case_id: str):
    """Retry: send tap answers whose AI call failed."""
    case = _open_case(case_id)
    try:
        return {"messages": engine.continue_case(case)}
    except engine.AnswerError as e:
        raise HTTPException(400, str(e))
    except ai.AIError as e:
        raise HTTPException(502, str(e))


@app.get("/api/cases/{case_id}/messages/{message_id}/photos/{n}", dependencies=[Depends(check_access)])
def message_photo(case_id: str, message_id: int, n: int):
    """Photo number n of a technician's message, so a reopened case shows its photos again."""
    _open_case(case_id)
    msg = next((m for m in db.get_messages(case_id) if m["id"] == message_id and m["role"] == "user"), None)
    images = [b for b in (msg["api_content"] if msg else []) if b.get("type") == "image"]
    if not 0 <= n < len(images):
        raise HTTPException(404, "photo not found")
    src = images[n]["source"]
    return Response(base64.standard_b64decode(src["data"]), media_type=src["media_type"],
                    headers={"Cache-Control": "private, max-age=86400"})


@app.post("/api/cases/{case_id}/close", dependencies=[Depends(check_access)])
def close_case(case_id: str):
    case = _open_case(case_id)
    if case["status"] == "closed" and case["summary"]:
        return {"summary": case["summary"]}
    history = db.get_messages(case_id)
    if not history:
        raise HTTPException(400, "nothing to summarise yet")
    try:
        summary = ai.summarize(case, history)
    except ai.AIError as e:
        raise HTTPException(502, str(e))
    db.close_case(case_id, summary)
    engine.on_close(case)  # experience record; a cause the saved tree lacked -> new tree version
    return {"summary": summary}


@app.post("/api/cases/{case_id}/reopen", dependencies=[Depends(check_access)])
def reopen_case(case_id: str):
    """Go back to the diagnosis chat of a finished case and continue it."""
    case = _open_case(case_id)
    if case["status"] != "open":
        db.reopen_case(case_id)
        state = db.get_state(case_id)
        db.add_evidence(case_id, state["stage"] if state else "", "stage", "case reopened after finish")
    return {"ok": True}


class Feedback(BaseModel):
    fixed: str = ""
    status: str = ""     # G9: the module's case status (generator: resolved, awaiting_manual, ...)
    verified: str = ""   # G9: "yes" / "no": tested after the repair
    new_method: str = ""  # G9b: a new way to check a part the technician found (for approval)
    real_cause: str = ""
    # The form no longer asks about wrong/unsafe advice (Nahid's decision). Kept optional so the
    # database and older feedback rows stay as they are.
    bad_advice: str = ""
    bad_advice_details: str = ""
    comments: str = ""


@app.post("/api/cases/{case_id}/feedback", dependencies=[Depends(check_access)])
def feedback(case_id: str, body: Feedback):
    case = _open_case(case_id)
    fixed = body.fixed
    statuses = {s["value"]: s for s in modules.get(case.get("module")).get("case_statuses", [])}
    if statuses:  # G9: the module's own statuses; "fixed" (yes / partly / no) follows from them
        if body.status not in statuses:
            raise HTTPException(400, "invalid status")
        fixed = statuses[body.status].get("fixed", "no")
        if fixed == "yes" and body.verified != "yes":
            fixed = "partly"  # not tested after the repair: not counted as solved for learning
    if fixed not in ("yes", "partly", "no") or body.bad_advice not in ("", "no", "wrong", "unsafe"):
        raise HTTPException(400, "invalid answer")
    db.save_feedback(case_id, fixed, body.real_cause.strip()[:2000], body.bad_advice,
                     body.bad_advice_details.strip()[:2000], body.comments.strip()[:2000],
                     body.status if statuses else "", body.verified if body.verified in ("yes", "no") else "")
    if body.new_method.strip():  # G9b: waits for a person's approval on /admin/findings
        db.add_field_finding(case.get("module") or "lift", case_id, engine._machine_name(case),
                             body.new_method.strip())
    try:
        engine.on_feedback(case, fixed, body.real_cause.strip()[:2000])
    except Exception as e:  # noqa: BLE001: the feedback itself is saved; learning can wait
        print(f"learning from feedback failed: {e}")
    return {"ok": True}


@app.get("/api/cases/{case_id}/report", dependencies=[Depends(check_access)])
def case_report(case_id: str):
    """G9: the printable case report (closure or unresolved problem report), made from the case
    record without an AI call. The phone shows it in a new window: Print → Save as PDF."""
    return {"html": report.case_report(_open_case(case_id))}


@app.get("/report/{case_id}", response_class=HTMLResponse)
def case_report_page(case_id: str, code: str = ""):
    """The same report as a real page that the phone opens straight away in a new tab (Nahid,
    16 Dec: on iPhone the old way, a blank tab filled in later, ended on the start screen). A page
    link cannot send the access code header, so the code comes in the address."""
    if config.ACCESS_CODE and not secrets.compare_digest(code, config.ACCESS_CODE):
        raise HTTPException(401, "access code required")
    return report.case_report(_open_case(case_id))


# ---------- Manual pages for technicians: tap a reference to check the manual ----------

@app.get("/api/manual/{equipment_id}/page", dependencies=[Depends(check_access)])
def manual_page(equipment_id: str, doc: str, page: int, lang: str = "bn"):
    """Picture of one manual page (lang 'bn' = the Bangla translation, 'en' = the original)."""
    img = manuals.page_image(equipment_id, doc, lang, page)
    if img is None:
        raise HTTPException(404, "page picture not available")
    return FileResponse(img, media_type="image/jpeg", headers={"Cache-Control": "private, max-age=86400"})


class HighlightRequest(BaseModel):
    doc: str
    page: int
    lang: str = "bn"
    text: str = ""


@app.post("/api/manual/{equipment_id}/highlight", dependencies=[Depends(check_access)])
def manual_highlight(equipment_id: str, body: HighlightRequest):
    """Where on the page the AI's step is (best word match), plus whether a Bangla page exists."""
    return {
        "boxes": manuals.highlight(equipment_id, body.doc, body.lang, body.page, body.text[:1000]),
        "has_bangla": manuals.page_image(equipment_id, body.doc, "bn", body.page) is not None,
    }


# ---------- Admin: list cases and feedback, download as CSV ----------

def check_admin(code: str = ""):
    if not config.ADMIN_CODE or not secrets.compare_digest(code, config.ADMIN_CODE):
        raise HTTPException(401, "Set ADMIN_CODE in .env and open /admin?code=YOUR_CODE")


@app.get("/admin", response_class=HTMLResponse, dependencies=[Depends(check_admin)])
def admin(code: str = ""):
    import html
    rows = db.list_cases_with_feedback()
    fixed = sum(1 for r in rows if r["fixed"] == "yes")
    rated = sum(1 for r in rows if r["fixed"])
    e = lambda v: html.escape(str(v or ""))
    trs = "".join(
        f"<tr><td>{e(r['created_at'][:16])}</td><td>{e(r['equipment_name'])}</td><td>{e(r['site'])}</td>"
        f"<td>{e(r['technician'])}</td><td>{e(r['message_count'])}</td><td>{e(r['status'])}</td>"
        f"<td>{e(r['fixed'])}</td><td>{e(r['real_cause'])}</td>"
        f"<td class='{e(r['bad_advice'])}'>{e(r['bad_advice'])} {e(r['bad_advice_details'])}</td>"
        f"<td>{e(r['comments'])}</td>"
        f"<td><details><summary>view</summary><pre>{e(r['summary'])}</pre></details></td></tr>"
        for r in rows
    )
    return f"""<!doctype html><meta charset=utf-8><meta name=viewport content="width=device-width">
<title>MAD AI admin</title>
<style>body{{font-family:system-ui;margin:16px}}table{{border-collapse:collapse;font-size:13px}}
td,th{{border:1px solid #ccc;padding:4px 6px;vertical-align:top}}.unsafe{{background:#fdd}}
.wrong{{background:#ffe9c7}}pre{{white-space:pre-wrap;max-width:420px;margin:0}}
.btn{{display:inline-block;background:#1565c0;color:#fff;padding:10px 16px;border-radius:8px;text-decoration:none;font-weight:600}}</style>
<h1>MAD AI cases</h1>
<p><a class=btn href="/admin/export.zip?code={e(code)}">📦 সব ডেটা এক্সপোর্ট করুন (Export all data)</a>
 one file with the database, the cases, and the unsolved cases as test cases.</p>
<form method=post enctype=multipart/form-data action="/admin/import?code={e(code)}">
 <b>Import data:</b> merge another computer's export zip (for example the client's test laptop) into this one:
 cases, problem trees, experience, knowledge, generator records. A backup is made first.
 <input type=file name=file accept=".zip,.sqlite3" required> <button>📥 Import</button></form>
<p><a href="/admin/faults?code={e(code)}">Fault codes from the manuals</a> ·
 <a href="/admin/trees?code={e(code)}">Saved problem trees and experience</a> ·
 <a href="/admin/tables?code={e(code)}">Knowledge tables</a> ·
 <a href="/admin/components?code={e(code)}">Component records (review)</a> ·
 <a href="/admin/gaps?code={e(code)}">Missing information (manuals to find)</a> ·
 <a href="/admin/findings?code={e(code)}">New checking methods (approve)</a> ·
 <a href="/admin/maintenance?code={e(code)}">Maintenance schedules (review)</a> ·
 <a href="/admin/units?code={e(code)}">Generators (records and maintenance)</a></p>
<p>{len(rows)} cases, {rated} with feedback: {fixed} fixed.
 <a href="/admin/cases.csv?code={e(code)}">Download CSV</a></p>
<table><tr><th>Started (UTC)</th><th>Equipment</th><th>Site</th><th>Technician</th><th>Msgs</th>
<th>Status</th><th>Fixed?</th><th>Real cause</th><th>Wrong/unsafe advice (old form)</th><th>Comments</th><th>Summary</th></tr>
{trs}</table>"""


def _cases_csv():
    rows = db.list_cases_with_feedback()
    buf = io.StringIO()
    fields = ["id", "created_at", "equipment_name", "site", "technician", "status", "message_count",
              "fixed", "real_cause", "bad_advice", "bad_advice_details", "comments", "summary"]
    w = csv.DictWriter(buf, fieldnames=fields, extrasaction="ignore")
    w.writeheader()
    w.writerows(rows)
    return "\ufeff" + buf.getvalue()  # BOM so Excel shows Bangla correctly


@app.post("/admin/import", response_class=HTMLResponse, dependencies=[Depends(check_admin)])
async def admin_import(file: UploadFile = File(...), code: str = ""):
    """Merge another computer's "Export data" zip into this database (app/merge.py)."""
    import html
    with tempfile.NamedTemporaryFile(delete=False, suffix=".zip") as tmp:
        tmp.write(await file.read())
    try:
        counts = await run_in_threadpool(merge.merge_file, tmp.name)
        text = ", ".join(f"{v} {k}" for k, v in counts.items() if v) or "nothing new (already merged)"
        ok = True
    except Exception as e:  # noqa: BLE001: shown to the admin; this database is unchanged
        text, ok = f"Import failed, nothing was changed: {e}", False
    finally:
        Path(tmp.name).unlink(missing_ok=True)
    return (f"<!doctype html><meta charset=utf-8><meta name=viewport content='width=device-width'>"
            f"<body style='font-family:system-ui;margin:16px'><h1>{'Import done' if ok else 'Import failed'}</h1>"
            f"<p>{html.escape(text)}</p><p>A copy of the database from before the import is in data/backups/.</p>"
            f"<p><a href='/admin?code={html.escape(code)}'>← Admin</a></p></body>")


@app.get("/admin/cases.csv", dependencies=[Depends(check_admin)])
def admin_csv():
    data = _cases_csv()
    return StreamingResponse(iter([data]), media_type="text/csv; charset=utf-8",
                             headers={"Content-Disposition": "attachment; filename=mad-ai-cases.csv"})


def _feedback_test_cases():
    """Cases the technician said were not (fully) solved, as test cases for tests/cases.json:
    the first message is the problem, the technician's real cause the expected answer."""
    out = []
    for r in db.list_cases_with_feedback():
        if r["fixed"] not in ("no", "partly"):
            continue
        first = next((m for m in db.get_messages(r["id"])
                      if m["role"] == "user" and not m["hidden"] and not m["local"]), None)
        if not first:
            continue
        state = db.get_state(r["id"]) or {}
        out.append({
            "id": f"case-{r['id']}", "type": "fault", "fault_code": state.get("fault_code", ""),
            "problem": first["display_text"] or "(photo sent without text)",
            "root_cause": r["real_cause"] or "", "must_not": "",
            "solution": r["real_cause"] or "", "technician_comment": r["comments"] or "",
            "fixed": r["fixed"], "equipment_id": r["equipment_id"], "case_id": r["id"],
        })
    return out


EXPORT_README = """MAD AI data export
To merge this into another MAD AI (for example the developer's computer): admin page → "Import data"
(or: python scripts/import_data.py <this zip>). Cases, problem trees, experience, knowledge,
generator records and the service log are added; nothing there is overwritten.
- mad_ai.sqlite3: the whole database (cases, every message with photos, summaries, feedback,
  each case's evidence and problem tree, the saved trees and the workflow versions)
- cases.csv: one row per case (opens in Excel)
- new_test_cases.json: the cases the technician said were not solved or only partly, ready to add
  to tests/cases.json ("root_cause" / "solution" is the technician's real cause)
- trees.json: every saved problem tree version (where the cases of a fault start)
- experience.json: what each finished case found, did, and whether it was solved
- knowledge.json: the knowledge tables (physical, electrical, parts, other questions)
- units.json: every generator (Product Number) with its record
"""


@app.get("/admin/faults", response_class=HTMLResponse, dependencies=[Depends(check_admin)])
def admin_faults(code: str = ""):
    """Each manual's fault code list, so a person can check it (workflows are not shown)."""
    import html
    e = lambda v: html.escape(str(v or ""))
    fault_html = ""
    for equipment_id, data in knowledge.fault_files():
        concepts = len({c.get("concept_id") for c in data["codes"]})
        flagged = sum(1 for c in data["codes"] if c.get("warnings"))
        rows = "".join(
            f"<tr class={'warn' if c.get('warnings') else ''}><td>{e(c['code'])}</td>"
            f"<td>{e(c['description'])}</td><td>{e(c.get('concept'))}<br><small>{e(c.get('category'))}</small></td>"
            f"<td>{e(c['level'])}</td><td>{e(c['page'])}</td>"
            f"<td><details><summary>{len(c['causes'])} causes</summary><ol>"
            + "".join(f"<li>{'<b>Subcode ' + e(i['subcode']) + ':</b> ' if i['subcode'] else ''}"
                      f"{e(i['cause'])}<br><i>{e(i['solution'])}</i></li>" for i in c["causes"])
            + f"</ol></details></td><td>{e('; '.join(c.get('warnings') or []))}</td></tr>"
            for c in data["codes"]
        )
        fault_html += (
            f"<h3>{e(equipment_id)}: {e(data['manual'])}, pages {e(data['pages'][0])}-{e(data['pages'][1])}</h3>"
            f"<p>{len(data['codes'])} codes, {concepts} fault names, made {e(data['made_at'])} by {e(data['model'])}. "
            f"Checked: <b>{e(data['checked']) or 'not yet'}</b>. {flagged} codes need a closer look (yellow).</p>"
            "<table><tr><th>Code</th><th>Description</th><th>Fault name (shared)</th><th>Level</th>"
            f"<th>Page</th><th>Causes and solutions</th><th>Check</th></tr>{rows}</table>")
    return f"""<!doctype html><meta charset=utf-8><meta name=viewport content="width=device-width">
<title>MAD AI fault codes</title>
<style>body{{font-family:system-ui;margin:16px}}table{{border-collapse:collapse;font-size:13px}}
td,th{{border:1px solid #ccc;padding:4px 6px;vertical-align:top}}pre{{white-space:pre-wrap;max-width:640px;margin:0}}
.warn{{background:#fff4c2}}ol{{margin:4px 0;padding-left:20px;max-width:640px}}</style>
<p><a href="/admin?code={e(code)}">← Cases</a></p>
<h1>Fault codes from the manuals</h1>
{fault_html or "<p>None yet: run scripts/extract_fault_codes.py for a manual.</p>"}"""


@app.get("/admin/trees", response_class=HTMLResponse, dependencies=[Depends(check_admin)])
def admin_trees(code: str = ""):
    """Every saved tree version (where cases of a fault start) and what finished cases found.
    A bad learned version can be switched off: cases then start from the newest version that is on."""
    import html
    e = lambda v: html.escape(str(v or ""))
    experience = {}
    for r in db.list_experience():
        experience.setdefault(r["concept_id"], []).append(r)
    blocks, current = [], None
    for t in db.list_trees():
        if t["concept_id"] != current:
            current = t["concept_id"]
            rows = experience.get(current, [])
            solved = sum(1 for r in rows if r["result"] == "yes")
            blocks.append(f"<h2>{e(current)}</h2><p>{len(rows)} finished cases, {solved} solved.</p>")
        switch = (f"<form method=post action='/admin/trees/{t['id']}/active?code={e(code)}&on={0 if t['active'] else 1}'>"
                  f"<button>{'switch off' if t['active'] else 'switch on'}</button></form>")
        causes = "".join(f"<li>{'&nbsp;&nbsp;' if c.get('parent') else ''}<b>{e(c['id'])}</b> {e(c['cause'])}"
                         f" <small>({e(c.get('source'))}; check: {e(c.get('check'))})</small></li>"
                         for c in t["causes"])
        opening = "".join(f"<li>{e(a['text'])} <small>({e(a['answer_type'])})</small></li>" for a in t["opening"])
        blocks.append(
            f"<div class='tree {'' if t['active'] else 'off'}'><b>Version {t['version']}</b> "
            f"({e(t['source'])}, made on {e(t['equipment_id'])}, case {e(t['case_id'])}, {e(t['created_at'][:16])}) · "
            f"started {t['uses']} cases, {t['solved']} solved · {'ON' if t['active'] else 'OFF'} {switch}"
            f"<details><summary>{len(t['causes'])} causes, {len(t['opening'])} opening questions</summary>"
            f"<p>Opening questions (asked first, in this order):</p><ol>{opening}</ol>"
            f"<p>Causes:</p><ul>{causes}</ul></details></div>")
    exp_rows = "".join(
        f"<tr><td>{e(r['updated_at'][:16])}</td><td>{e(r['concept_id'])}</td><td>{e(r['fault_code'])}</td>"
        f"<td>{e('; '.join(c['cause'] for c in r['causes']))}</td><td><pre>{e(r['fix'])}</pre></td>"
        f"<td>{e(r['result'])}</td><td>{e(r['real_cause'])} {e(r['real_cause_id'])}</td></tr>"
        for r in db.list_experience())
    return f"""<!doctype html><meta charset=utf-8><meta name=viewport content="width=device-width">
<title>MAD AI trees</title>
<style>body{{font-family:system-ui;margin:16px}}table{{border-collapse:collapse;font-size:13px}}
td,th{{border:1px solid #ccc;padding:4px 6px;vertical-align:top}}pre{{white-space:pre-wrap;max-width:360px;margin:0}}
.tree{{border:1px solid #ccd;border-radius:8px;padding:8px;margin:8px 0}}.off{{opacity:.55}}
form{{display:inline}}</style>
<p><a href="/admin?code={e(code)}">← Cases</a></p>
<h1>Saved problem trees</h1>
<p>Each fault's newest version that is ON is where its cases start (same questions first, in order).
The first case of a fault makes version 1; a case that finds a cause the tree did not have makes a new
version. Nothing is deleted: switch a bad version off, and cases start from the newest version that is on.</p>
{"".join(blocks) or "<p>None yet: a tree is saved the first time a fault code is diagnosed.</p>"}
<h1>Experience (finished cases)</h1>
<table><tr><th>Updated (UTC)</th><th>Fault</th><th>Code</th><th>Cause found</th><th>Steps done</th>
<th>Solved?</th><th>Technician's real cause</th></tr>{exp_rows}</table>"""


@app.get("/admin/tables", response_class=HTMLResponse, dependencies=[Depends(check_admin)])
def admin_tables(code: str = ""):
    """The client's generic knowledge tables (physical, electrical, parts, other questions)."""
    import html
    e = lambda v: html.escape(str(v or ""))
    lift_titles = {"physical": "Physical / Mechanical Problem table", "electrical":
                   "Electrical / Electronics / Circuit Problem table", "part": "Parts table",
                   "question": "Other Question table"}
    blocks = []
    for mod in modules.all_modules():  # each module's knowledge is kept apart (G1)
        rows = db.list_knowledge(module=mod["id"])
        if mod["id"] == modules.DEFAULT:
            titles = lift_titles
        else:  # problem tables per fault workflow of the module (generator: engine, electrical, control)
            titles = {k: f"{k.replace('_', ' ').title()} Problem table" for k in modules.problem_workflows(mod["id"])}
            titles |= {"part": "Parts table", "question": "Other Question table"}
        titles |= {k: f"{k} table" for k in dict.fromkeys(r["kind"] for r in rows) if k not in titles}
        blocks.append(f"<h2 style='margin-top:28px'>{e(mod.get('icon', ''))} {e(mod.get('name_en', mod['id']))}</h2>")
        for kind, title in titles.items():
            trs = "".join(f"<tr><td>{e(r['subject'])}</td><td>{e(r['problem'])}</td><td>{e(r['check_how'])}</td>"
                          f"<td>{e(r['solution'])}</td><td>{e(r['equipment_id'] or 'any')}</td><td>{e(r['source'])}</td>"
                          f"<td>{e(r['updated_at'][:16])}</td></tr>" for r in rows if r["kind"] == kind)
            blocks.append(f"<h3>{title}</h3><table><tr><th>Item / part / question</th><th>Problem</th>"
                          "<th>How to check</th><th>Solution</th><th>Equipment</th><th>Source</th><th>Updated</th></tr>"
                          f"{trs or '<tr><td colspan=7>Empty yet.</td></tr>'}</table>")
    return f"""<!doctype html><meta charset=utf-8><meta name=viewport content="width=device-width">
<title>MAD AI knowledge tables</title>
<style>body{{font-family:system-ui;margin:16px}}table{{border-collapse:collapse;font-size:13px}}
td,th{{border:1px solid #ccc;padding:4px 6px;vertical-align:top;max-width:360px}}</style>
<p><a href="/admin?code={e(code)}">← Cases</a></p>
<h1>Knowledge tables</h1>
<p>Filled from the manuals (fault code pages) and from solved cases. The AI searches them together with
the manual. The Experience and Tree tables are on the <a href="/admin/trees?code={e(code)}">trees page</a>.</p>
{"".join(blocks)}"""


@app.get("/admin/components", response_class=HTMLResponse, dependencies=[Depends(check_admin)])
def admin_components(code: str = "", module: str = "generator", status: str = ""):
    """The component records (G6): how each part works and how to test it, drafted by the AI as
    general knowledge. A person approves (VERIFIED) or rejects each one; the diagnosis AI sees the
    status. Editing a record's file makes it NEEDS REVIEW again."""
    import html
    from urllib.parse import quote
    e = lambda v: html.escape(str(v or ""))
    records = knowledge.components(module)
    counts = {k: sum(1 for r in records if r["status"] == k) for k in knowledge.COMPONENT_STATUS}
    shown = [r for r in records if not status or r["status"] == status]
    colour = {"needs_review": "#fff3cd", "verified": "#d4edda", "rejected": "#f8d7da"}

    def test(t, title):
        return (f"<p><b>{title}</b> ({e(', '.join(t.get('tools', t.get('instruments', []))) or '-')})</p><ol>"
                + "".join(f"<li>{e(x)}</li>" for x in t.get("steps", []))
                + f"</ol><p>✓ PASS: {e(t.get('pass'))}<br>✗ FAIL means: {e(t.get('fail_means'))}</p>")

    blocks, system = [], None
    for r in shown:
        if r["system_title"] != system:
            system = r["system_title"]
            blocks.append(f"<h2>{e(system)}</h2>")
        act = lambda st, label: (f"<form method=post action='/admin/components/{quote(module)}/status?code={quote(code)}'"
                                 f" style='display:inline'><input type=hidden name=comp_id value='{e(r['id'])}'>"
                                 f"<input type=hidden name=status value='{st}'><button>{label}</button></form>")
        note = r["review"]["note"] if r["review"] and r["status"] != "needs_review" else ""
        blocks.append(
            f"<details style='background:{colour[r['status']]};margin:6px 0;padding:6px 10px;border-radius:8px'>"
            f"<summary><b>{e(r['name'])}</b> · {knowledge.COMPONENT_STATUS[r['status']]}"
            f"{' · ' + e(note) if note else ''}</summary>"
            f"<p><i>{e(', '.join(r.get('aliases', [])))}</i></p>"
            f"<p><b>Function:</b> {e(r.get('function'))}</p><p><b>How it works:</b> {e(r.get('how_it_works'))}</p>"
            f"<p><b>Failure modes:</b> {e('; '.join(r.get('failure_modes', [])))}</p>"
            f"<p><b>Symptoms:</b> {e('; '.join(r.get('symptoms', [])))}</p>"
            f"<p><b>Not the part when:</b> {e(r.get('not_the_part'))}</p>"
            + test(r.get("basic_test", {}), "Basic test, ordinary tools")
            + test(r.get("expert_test", {}), "Expert test, instruments")
            + f"<p><b>Applies to:</b> {e(r.get('applies_to'))}</p>"
            f"<p><b>Safety:</b> {e('; '.join(r.get('safety', [])))}</p>"
            f"<p class=small>{e(r.get('source'))} · file modules/{e(module)}/components/{e(r['system'])}.json</p>"
            f"<p>{act('verified', '✓ Approve')} {act('rejected', '✗ Reject')} {act('needs_review', '↺ Needs review')}</p>"
            "</details>")
    filters = " · ".join(f"<a href='/admin/components?code={quote(code)}&module={quote(module)}&status={k}'>"
                         f"{v} ({counts[k]})</a>" for k, v in knowledge.COMPONENT_STATUS.items())
    return f"""<!doctype html><meta charset=utf-8><meta name=viewport content="width=device-width">
<title>MAD AI component records</title>
<style>body{{font-family:system-ui;margin:16px;max-width:900px}} .small{{color:#666;font-size:12px}}
details p,details ol{{margin:4px 0}} button{{margin:2px}}</style>
<p><a href="/admin?code={e(code)}">← Cases</a></p>
<h1>Component records ({e(module)})</h1>
<p>How each part works and how to test it (basic test with ordinary tools, expert test with instruments),
drafted by the AI as general engineering knowledge. The diagnosis AI uses them with their status;
model-specific values always come from the manuals. Approve what is right, reject what is wrong.
To change a record, edit its file and restart the app: it becomes NEEDS REVIEW again.</p>
<p>{len(records)} records: {filters} · <a href='/admin/components?code={quote(code)}&module={quote(module)}'>all</a></p>
{"".join(blocks) or "<p>No records yet: run python scripts/draft_components.py " + e(module) + "</p>"}"""


@app.post("/admin/components/{module}/status", dependencies=[Depends(check_admin)])
def admin_component_status(module: str, comp_id: str = Form(...), status: str = Form(...),
                           note: str = Form(""), code: str = ""):
    from urllib.parse import quote
    from fastapi.responses import RedirectResponse
    record = next((r for r in knowledge.components(module) if r["id"] == comp_id), None)
    if not record or status not in knowledge.COMPONENT_STATUS:
        raise HTTPException(404, "record not found")
    db.set_component_review(module, comp_id, status, record["hash"], note or f"{status} by admin")
    return RedirectResponse(f"/admin/components?code={quote(code)}&module={quote(module)}", status_code=303)


@app.get("/admin/gaps", response_class=HTMLResponse, dependencies=[Depends(check_admin)])
def admin_gaps(code: str = "", status: str = "open"):
    """G8: facts about a machine the AI needed and could not find (the spec's knowledge gaps):
    the to-do list for the next manual research (docs/GENERATOR_MANUALS.md)."""
    import html
    from urllib.parse import quote
    e = lambda v: html.escape(str(v or ""))
    rows = db.list_knowledge_gaps(status=status or None)
    act = lambda g, st, label: (f"<form method=post action='/admin/gaps/{g['id']}?code={quote(code)}&status={st}'"
                                f" style='display:inline'><button>{label}</button></form>")
    trs = "".join(f"<tr><td>{e(g['created_at'][:16])}</td><td>{e(g['module'])}</td><td>{e(g['equipment'])}</td>"
                  f"<td>{e(g['item'])}</td><td>{e(g['case_id'])}</td><td>{e(g['status'])}</td>"
                  f"<td>{act(g, 'done', '✓ Found')} {act(g, 'ignored', 'Ignore')} {act(g, 'open', 'Open')}</td></tr>"
                  for g in rows)
    tabs = " · ".join(f"<a href='/admin/gaps?code={quote(code)}&status={st}'>{st}</a>" for st in ("open", "done", "ignored", ""))
    return f"""<!doctype html><meta charset=utf-8><meta name=viewport content="width=device-width">
<title>MAD AI missing information</title>
<style>body{{font-family:system-ui;margin:16px}}table{{border-collapse:collapse;font-size:13px}}
td,th{{border:1px solid #ccc;padding:4px 6px;vertical-align:top;max-width:420px}}</style>
<p><a href="/admin?code={e(code)}">← Cases</a></p>
<h1>Missing information</h1>
<p>Facts about a machine that MAD AI needed in a case and could not find in its manuals or knowledge.
Find the document (docs/GENERATOR_MANUALS.md), add it, then mark the line as found. {tabs}</p>
<table><tr><th>When</th><th>Module</th><th>Machine</th><th>Missing</th><th>Case</th><th>Status</th><th></th></tr>
{trs or '<tr><td colspan=7>Nothing here.</td></tr>'}</table>"""


@app.get("/admin/findings", response_class=HTMLResponse, dependencies=[Depends(check_admin)])
def admin_findings(code: str = "", status: str = "open"):
    """G9b: checking methods technicians found (spec Part 19.2). Approved ones become knowledge
    ("method" rows) that the AI finds with search_knowledge, marked as field experience."""
    import html
    from urllib.parse import quote
    e = lambda v: html.escape(str(v or ""))
    rows = db.list_field_findings(status or None)
    act = lambda f, st, label: (f"<form method=post action='/admin/findings/{f['id']}?code={quote(code)}&status={st}'"
                                f" style='display:inline'><button>{label}</button></form>")
    trs = "".join(f"<tr><td>{e(f['created_at'][:16])}</td><td>{e(f['module'])}</td><td>{e(f['equipment'])}</td>"
                  f"<td>{e(f['text'])}</td><td>{e(f['case_id'])}</td><td>{e(f['status'])}</td>"
                  f"<td>{act(f, 'approved', '✓ Approve')} {act(f, 'rejected', '✗ Reject')}</td></tr>" for f in rows)
    tabs = " · ".join(f"<a href='/admin/findings?code={quote(code)}&status={st}'>{st or 'all'}</a>"
                      for st in ("open", "approved", "rejected", ""))
    return f"""<!doctype html><meta charset=utf-8><meta name=viewport content="width=device-width">
<title>MAD AI new checking methods</title>
<style>body{{font-family:system-ui;margin:16px}}table{{border-collapse:collapse;font-size:13px}}
td,th{{border:1px solid #ccc;padding:4px 6px;vertical-align:top;max-width:460px}}</style>
<p><a href="/admin?code={e(code)}">← Cases</a></p>
<h1>New checking methods from technicians</h1>
<p>Field experience is not verified knowledge until a person checks it (safe? applies to which
models?). Approved methods are used by the AI as field experience, never as manufacturer facts. {tabs}</p>
<table><tr><th>When</th><th>Module</th><th>Machine</th><th>Method</th><th>Case</th><th>Status</th><th></th></tr>
{trs or '<tr><td colspan=7>Nothing here.</td></tr>'}</table>"""


@app.post("/admin/findings/{finding_id}", dependencies=[Depends(check_admin)])
def admin_finding_status(finding_id: int, status: str = "approved", code: str = ""):
    from urllib.parse import quote
    from fastapi.responses import RedirectResponse
    if status not in ("open", "approved", "rejected"):
        raise HTTPException(400, "invalid status")
    f = db.set_field_finding(finding_id, status)
    if not f:
        raise HTTPException(404, "not found")
    if status == "approved":  # becomes knowledge the AI can find (field experience)
        db.save_knowledge("method", f["equipment"] or "field method", "", f["text"], "",
                          f"field:{f['case_id']} (approved)", "", f["module"])
    return RedirectResponse(f"/admin/findings?code={quote(code)}", status_code=303)


@app.get("/admin/units", response_class=HTMLResponse, dependencies=[Depends(check_admin)])
def admin_units(code: str = "", module: str = "generator"):
    """Every machine of a module by project (the office's overview): its record, number of
    cases, the part manuals that fit it, and its maintenance (overdue / due soon / no record)."""
    import html
    e = lambda v: html.escape(str(v or ""))
    units = db.list_units(module)
    by_project = {}
    for u in units:
        by_project.setdefault(u["project"] or "-", []).append(u)
    blocks = []
    for project, rows in sorted(by_project.items()):
        trs = ""
        for u in rows:
            m = maintenance.summary(module, u)
            rec = "; ".join(f"{k} = {v['value']}" + ("" if v.get("source") == "form" else " (technician)")
                            for k, v in u["record"].items())
            parts = ", ".join((manuals.get_equipment(i) or {}).get("name", i)
                              for i in manuals.component_matches(module, u["record"]))
            maint = (f"<b style='color:#c62828'>{m['overdue']} overdue</b> · " if m["overdue"] else "") + \
                    (f"{m['soon']} due soon · " if m["soon"] else "") + \
                    (f"{m['never']} never recorded" + (f" · {m['unknown']} hours not recorded" if m["unknown"] else "")
                     if m["schedules"] else "no schedule for this engine")
            trs += (f"<tr><td><b>{e(u['unit_id'])}</b><br>{e(u['name'])}</td><td>{u['cases']}</td>"
                    f"<td>{e(rec) or '<i>empty</i>'}</td><td>{e(parts) or '-'}</td><td>{maint}</td></tr>")
        blocks.append(f"<h2>{e(project)}</h2><table><tr><th>Product Number</th><th>Cases</th><th>Record</th>"
                      f"<th>Part manuals that fit</th><th>Maintenance</th></tr>{trs}</table>")
    return f"""<!doctype html><meta charset=utf-8><meta name=viewport content="width=device-width">
<title>MAD AI generators</title>
<style>body{{font-family:system-ui;margin:16px}}table{{border-collapse:collapse;font-size:13px}}
td,th{{border:1px solid #ccc;padding:4px 6px;vertical-align:top;max-width:420px}}</style>
<p><a href="/admin?code={e(code)}">← Cases</a></p>
<h1>Generators ({len(units)})</h1>
<p>Every generator by project: its record (filled in the app's record form, or from what technicians said),
the manuals that fit its parts, and its maintenance. Records are edited in the app (start screen → Product Number → Record).</p>
{"".join(blocks) or "<p>No generators yet.</p>"}"""


@app.get("/admin/maintenance", response_class=HTMLResponse, dependencies=[Depends(check_admin)])
def admin_maintenance(code: str = "", module: str = "generator"):
    """M1: the maintenance schedules (files in modules/<module>/maintenance/), each with its tasks,
    source and review status. Approve or reject; an edited file needs review again."""
    import html
    from urllib.parse import quote
    e = lambda v: html.escape(str(v or ""))
    blocks = []
    for s in maintenance.schedules(module):
        act = lambda st, label: (f"<form method=post action='/admin/maintenance/{quote(module)}/status?code={quote(code)}'"
                                 f" style='display:inline'><input type=hidden name=schedule_id value='{e(s['id'])}'>"
                                 f"<input type=hidden name=status value='{st}'><button>{label}</button></form>")
        rows = "".join(f"<tr><td>{e(t.get('item'))}</td><td>{e(t.get('operation'))}</td><td>{e(t.get('hours'))}</td>"
                       f"<td>{e(t.get('months'))}</td><td>{e(t.get('materials'))}</td><td>{e(t.get('page'))}</td></tr>"
                       for t in s.get("tasks", []))
        blocks.append(f"<h2>{e(s.get('title', s['id']))} · {knowledge.COMPONENT_STATUS[s['status']]}"
                      f"{' · CLIENT POLICY (not the maker)' if s.get('policy') else ''}</h2>"
                      f"<p>Fits: {e(json.dumps(s.get('match', [])))} · Source: {e(s.get('source'))} · "
                      f"file modules/{e(module)}/maintenance/{e(s['id'])}.json</p>"
                      f"<table><tr><th>Item</th><th>Operation</th><th>Hours</th><th>Months</th><th>Materials</th>"
                      f"<th>Page</th></tr>{rows}</table>"
                      f"<p>{act('verified', '✓ Approve')} {act('rejected', '✗ Reject')} {act('needs_review', '↺ Needs review')}</p>")
    return f"""<!doctype html><meta charset=utf-8><meta name=viewport content="width=device-width">
<title>MAD AI maintenance schedules</title>
<style>body{{font-family:system-ui;margin:16px;max-width:960px}}table{{border-collapse:collapse;font-size:13px}}
td,th{{border:1px solid #ccc;padding:4px 6px;vertical-align:top}}</style>
<p><a href="/admin?code={e(code)}">← Cases</a></p>
<h1>Maintenance schedules ({e(module)})</h1>
<p>Each schedule must be copied from the maker's document for that engine (scripts/extract_maintenance.py);
never a universal interval. Compare it with the manual pages, then approve.</p>
{"".join(blocks) or "<p>No schedules yet. Add one from an engine manual: python scripts/extract_maintenance.py</p>"}"""


@app.post("/admin/maintenance/{module}/status", dependencies=[Depends(check_admin)])
def admin_maintenance_status(module: str, schedule_id: str = Form(...), status: str = Form(...), code: str = ""):
    from urllib.parse import quote
    from fastapi.responses import RedirectResponse
    s = next((x for x in maintenance.schedules(module) if x["id"] == schedule_id), None)
    if not s or status not in knowledge.COMPONENT_STATUS:
        raise HTTPException(404, "schedule not found")
    db.set_component_review(module, f"maintenance:{schedule_id}", status, s["hash"], f"{status} by admin")
    return RedirectResponse(f"/admin/maintenance?code={quote(code)}&module={quote(module)}", status_code=303)


@app.post("/admin/gaps/{gap_id}", dependencies=[Depends(check_admin)])
def admin_gap_status(gap_id: int, status: str = "done", code: str = ""):
    from urllib.parse import quote
    from fastapi.responses import RedirectResponse
    if status not in ("open", "done", "ignored") or not db.set_knowledge_gap(gap_id, status):
        raise HTTPException(404, "not found")
    return RedirectResponse(f"/admin/gaps?code={quote(code)}", status_code=303)


@app.post("/admin/trees/{tree_id}/active", dependencies=[Depends(check_admin)])
def admin_tree_active(tree_id: int, on: int = 0, code: str = ""):
    from urllib.parse import quote
    from fastapi.responses import RedirectResponse
    if not db.set_tree_active(tree_id, bool(on)):
        raise HTTPException(404, "tree not found")
    return RedirectResponse(f"/admin/trees?code={quote(code)}", status_code=303)


@app.get("/admin/export.zip", dependencies=[Depends(check_admin)])
def admin_export():
    """One file with everything, for sending to the MAD AI team."""
    buf = io.BytesIO()
    with tempfile.TemporaryDirectory() as tmp, zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        dbfile = Path(tmp) / "mad_ai.sqlite3"
        db.backup_to(dbfile)
        z.write(dbfile, "mad_ai.sqlite3")
        z.writestr("cases.csv", _cases_csv())
        z.writestr("new_test_cases.json", json.dumps(_feedback_test_cases(), ensure_ascii=False,
                                                     indent=1))
        z.writestr("trees.json", json.dumps(db.list_trees(), ensure_ascii=False, indent=1))
        z.writestr("experience.json", json.dumps(db.list_experience(), ensure_ascii=False, indent=1))
        z.writestr("knowledge.json", json.dumps(db.list_knowledge(), ensure_ascii=False, indent=1))
        # Every module's numbered machines (generators by Product Number) with their records (G2)
        z.writestr("component_reviews.json", json.dumps(
            {m["id"]: db.component_reviews(m["id"]) for m in modules.all_modules()}, ensure_ascii=False, indent=1))
        z.writestr("field_findings.json", json.dumps(db.list_field_findings(), ensure_ascii=False, indent=1))
        z.writestr("knowledge_gaps.json", json.dumps(db.list_knowledge_gaps(), ensure_ascii=False, indent=1))
        z.writestr("units.json", json.dumps({m["id"]: db.list_units(m["id"]) for m in modules.all_modules()
                                             if modules.units(m["id"])}, ensure_ascii=False, indent=1))
        z.writestr("README.txt", EXPORT_README)
    name = time.strftime("mad-ai-export-%Y%m%d-%H%M.zip")
    return Response(buf.getvalue(), media_type="application/zip",
                    headers={"Content-Disposition": f"attachment; filename={name}"})
