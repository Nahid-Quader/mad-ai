"""MAD AI prototype web server."""

import base64
import csv
import io
import json
import tempfile
import time
import zipfile
from pathlib import Path

from fastapi import BackgroundTasks, Depends, FastAPI, File, Form, HTTPException, UploadFile
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse, HTMLResponse, Response, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from . import accounts, admin_ui, ai, config, db, email_setup, engine, i18n, knowledge, mailer, maintenance, manual_admin, manuals, merge, modules, report, situation, sites, social, uploads, whats_new
from .i18n import t

app = FastAPI(title="MAD AI prototype")
app.add_middleware(i18n.LanguageMiddleware)  # Bangla or English for every page and message
db.init()
for _warning in knowledge.load_workflows():  # new workflow files become new versions
    print(f"WORKFLOW WARNING: {_warning}")
knowledge.load_manual_knowledge()  # each manual's parts and problem rows into the knowledge tables
uploads.recover()  # uploads that were being read when the app was closed
knowledge.load_starter_trees()  # checked starter trees for faults that have no tree yet

STATIC = config.ROOT / "static"


class Static(StaticFiles):
    """Phones ask each time whether a file changed (cheap: "not changed" has no content). Without
    this the Android app, which has no reload button, could keep an old version for days."""

    def file_response(self, *args, **kwargs):
        response = super().file_response(*args, **kwargs)
        response.headers["Cache-Control"] = "no-cache"
        return response


app.mount("/static", Static(directory=STATIC), name="static")


accounts.ensure_first_admin()
app.include_router(accounts.router)
app.include_router(social.router)
app.include_router(email_setup.router)
app.include_router(manual_admin.router)
app.include_router(sites.router)
current_user, own_case, check_admin = accounts.current_user, accounts.own_case, accounts.check_admin


def only_own(user):
    """The user id to filter lists by: a technician sees their own cases, an admin everybody's."""
    return None if user["role"] == "admin" else user["id"]


def _open_case(case_id):
    case = db.get_case(case_id)
    if not case:
        raise HTTPException(404, "case not found")
    return case


@app.get("/")
def index():
    return FileResponse(STATIC / "index.html", headers={"Cache-Control": "no-cache"})


@app.get("/.well-known/assetlinks.json", include_in_schema=False)
def assetlinks():
    """Lets Android open links to this server (emails) in the MAD AI app: names the app and the key
    it is signed with. Written by scripts/build_apk.py."""
    file = STATIC / "assetlinks.json"
    if not file.exists():
        raise HTTPException(404, "no app built yet")
    return FileResponse(file, media_type="application/json")


@app.get("/api/config")
def public_config():
    return {"version": config.VERSION, "mock": config.MOCK_AI, "country": config.COUNTRY,
            "practice": config.PRACTICE, "emergency_number": config.EMERGENCY_NUMBER,
            "mail": mailer.configured(), "providers": social.available()}


@app.get("/api/whats-new")
def news(user=Depends(current_user)):
    """The window with the major changes of this version: admins only."""
    return whats_new.for_admin() if user["role"] == "admin" else {"changes": []}


@app.get("/api/modules", dependencies=[Depends(current_user)])
def module_list():
    """The modules for the start screen (Elevator, Generator, ...), in menu order: only those
    that have equipment to choose."""
    have = {e["module"] for e in manuals.list_equipment()}
    return [modules.public(m["id"]) for m in modules.all_modules() if m["id"] in have]


@app.get("/api/equipment", dependencies=[Depends(current_user)])
def equipment(module: str = ""):
    # Not chosen on the start screen: part manuals (G7: a controller's, an AVR's, ...; a generator case
    # uses those that fit its record), extra documents of another entry and general documents.
    return [e for e in manuals.list_equipment()
            if (not module or e["module"] == module) and not (e["component"] or e["goes_with"] or e["document"])]


@app.get("/api/projects")
def projects(module: str = "", user=Depends(current_user)):
    """Project names used before, for the suggestions on the start screen: only the chosen
    module's (Nahid, 16 Dec: a generator project must not suggest lift projects)."""
    return db.list_projects(module or None, only_own(user))


@app.get("/api/history")
def history(project: str = "", module: str = "", user=Depends(current_user)):
    """The user's own earlier cases, open or finished, newest first (an admin sees everybody's),
    optionally of one project; only the chosen module's cases when a module is given."""
    return db.list_cases_brief(project, module=module or None, user_id=only_own(user))


@app.get("/api/units", dependencies=[Depends(current_user)])
def unit_list(module: str, project: str = ""):
    """The machines (generators by Product Number) of a module, optionally of one project, each
    with its maintenance counts (M4: overdue / due soon) for the card."""
    return [dict(u, maintenance=maintenance.summary(module, u)) for u in db.list_units(module, project)]


# {unit_id:path}: a Product Number may contain "/" (HEMS/G/01); a plain {unit_id} gave "not found".
@app.get("/api/units/{module}/{unit_id:path}/maintenance", dependencies=[Depends(current_user)])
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
    notes: str = ""


@app.post("/api/units/{module}/{unit_id:path}/service")
def unit_service(module: str, unit_id: str, body: ServiceIn, user=Depends(current_user)):
    """M2: log a service (tasks done, running hours, parts). The record's running hours follow."""
    unit = db.get_unit(module, unit_id)
    if not unit:
        raise HTTPException(404, "not found")
    if not maintenance._date(body.date):
        raise HTTPException(400, t("তারিখ দিন।", "Enter the date."))
    hours = i18n.number(body.hours) if body.hours.strip() else None
    if body.hours.strip() and hours is None:
        raise HTTPException(400, t("Running hours একটি সংখ্যা দিন।", "Running hours: enter a number."))
    if not body.tasks and not body.notes.strip() and not body.parts.strip():
        raise HTTPException(400, t("কী কাজ হয়েছে বাছুন বা লিখুন।", "Choose or write what was done."))
    db.add_service(module, unit_id, body.date[:10], hours, body.tasks[:100], body.parts.strip(),
                   user["name"], body.notes.strip())
    now = maintenance.running_hours(unit["record"])
    if hours is not None and (now is None or hours >= now):
        db.save_unit(module, unit_id, values={"running_hours": f"{hours:g}"}, source="form")
    return unit_maintenance(module, unit_id)


@app.get("/api/units/{module}/{unit_id:path}", dependencies=[Depends(current_user)])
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


@app.post("/api/units", dependencies=[Depends(current_user)])
def unit_save(body: UnitIn):
    """Add a machine or change its record (the form on the start screen)."""
    if not modules.units(body.module):
        raise HTTPException(400, "this module has no numbered machines")
    if not db.unit_key(body.unit_id):
        raise HTTPException(400, t("Product Number লিখুন।", "Enter the Product Number."))
    known = set(modules.field_labels(body.module))
    values = {k: v for k, v in body.values.items() if k in known}
    return db.save_unit(body.module, body.unit_id, body.project, body.name.strip(), values, "form")


class NewCase(BaseModel):
    equipment_id: str
    site: str = ""
    unit_id: str = ""
    language: str = "bn"  # G3: "bn" (Bangla, default) or "en" (English)
    situation: dict = {}  # the elevator's screen before the chat (app/situation.py)
    mode: str = "diagnostic"  # "auto" (likely solutions first) or "diagnostic" (step by step)


@app.post("/api/cases")
def new_case(body: NewCase, user=Depends(current_user)):
    eq = manuals.get_equipment(body.equipment_id)
    if not eq:
        raise HTTPException(400, "unknown equipment")
    if not body.site.strip():
        # The project is how earlier cases are found (client's rule 5; IDs come later).
        raise HTTPException(400, t("প্রজেক্টের নাম লিখুন।", "Enter the project name."))
    site = " ".join(body.site.split())[:200]
    unit_id = db.unit_key(body.unit_id)
    units = modules.units(eq["module"])
    if units and units.get("required") and not unit_id:
        raise HTTPException(400, t(f"{units.get('label', 'Product Number')} বাছুন বা যোগ করুন।",
                                   f"Choose or add the {units.get('label', 'Product Number')}."))
    if unit_id and not db.get_unit(eq["module"], unit_id):
        db.save_unit(eq["module"], unit_id, site)  # a new machine: its record is filled later
    case_id = db.create_case(eq["id"], eq["name"], site, user["name"],
                             eq["module"], unit_id, "en" if body.language == "en" else "bn", user["id"],
                             situation.clean(body.situation) if modules.get(eq["module"]).get("start_situation") else None)
    case = db.get_case(case_id)
    engine.start_mode(case, body.mode)
    lines = situation.lines(case)
    for line in lines:  # in the report and the manufacturer email with the other facts
        db.add_evidence(case_id, "confirm", "recorded", line)
    return {"case_id": case_id, "situation": lines}


class LanguageIn(BaseModel):
    language: str


@app.post("/api/cases/{case_id}/language", dependencies=[Depends(own_case)])
def case_language(case_id: str, body: LanguageIn):
    """The app's language was changed: the case follows. The question on the screen (and those the
    app asks after it) are translated; the AI writes in the new language from its next reply on;
    older messages stay as they were written."""
    case = _open_case(case_id)
    lang = "en" if body.language == "en" else "bn"
    engine.set_language(case, lang)
    return {"language": lang}


class ModeIn(BaseModel):
    mode: str
    filled: list[str | None] = []  # answers already given on the card on the screen


@app.post("/api/cases/{case_id}/mode", dependencies=[Depends(own_case)])
def case_mode(case_id: str, body: ModeIn):
    """Auto or Diagnostic for this case. With a question or solution on the screen the AI goes on in the
    new mode at once."""
    case = _open_case(case_id)
    if case["status"] != "open":
        raise HTTPException(400, t("কেসটি শেষ করা হয়েছে।", "This case is finished."))
    try:
        shown = engine.set_mode(case, body.mode, [v and v[:500] for v in body.filled[:20]])
    except engine.AnswerError as e:
        raise HTTPException(400, str(e))
    except ai.AIError as e:
        raise HTTPException(502, str(e))
    return {"messages": shown, "mode": body.mode}


@app.get("/api/cases/{case_id}", dependencies=[Depends(own_case)])
def get_case(case_id: str):
    case = _open_case(case_id)
    msgs = [
        {"id": m["id"], "role": m["role"], "text": m["display_text"], "citations": m["citations"],
         "photo_count": m["photo_count"],
         "ai": m["role"] == "assistant" and not m["local"]} | engine.shown_meta(m["meta"])
        for m in db.get_messages(case_id) if not m["hidden"]
    ]
    state = engine.get_state(case)
    return {"case": case | {"situation": situation.lines(case), "current": situation.of(case).get("current", "")}, "messages": msgs,
            # an ask on screen waits for a tap; or tap answers wait to be sent (after an error)
            "waiting": state["current"] is not None, "mode": state["mode"],
            "retry": bool(state["answers"]) and state["current"] is None}


@app.post("/api/cases/{case_id}/messages", dependencies=[Depends(own_case)])
async def send_message(case_id: str, text: str = Form(""), filled: str = Form("[]"), photos: list[UploadFile] = File(default=[])):
    case = _open_case(case_id)
    if case["status"] != "open":
        raise HTTPException(400, t("কেসটি শেষ করা হয়েছে।", "This case is finished."))
    text = text.strip()
    if not text and not photos:
        raise HTTPException(400, t("কিছু লিখুন বা ছবি দিন।", "Write something or add a photo."))
    try:  # answers already given on the card on the screen, sent along so they are not lost
        filled = [str(v)[:500] if v is not None else None for v in json.loads(filled)][:20]
    except (ValueError, TypeError):
        filled = []
    if len(photos) > config.MAX_PHOTOS_PER_MESSAGE:
        raise HTTPException(400, t(f"একবারে সর্বোচ্চ {config.MAX_PHOTOS_PER_MESSAGE}টি ছবি।",
                                   f"At most {config.MAX_PHOTOS_PER_MESSAGE} photos at once."))

    content = []
    for p in photos:
        data = await p.read()
        if len(data) > config.MAX_PHOTO_BYTES:
            raise HTTPException(400, t("ছবিটি বেশি বড় (সর্বোচ্চ 5 MB)।", "The photo is too large (max 5 MB)."))
        media_type = p.content_type if p.content_type in (
            "image/jpeg", "image/png", "image/webp", "image/gif") else None
        if not media_type:
            raise HTTPException(400, t("ছবি JPEG, PNG, WebP বা GIF হতে হবে।", "Photos must be JPEG, PNG, WebP or GIF."))
        content.append({"type": "image", "source": {
            "type": "base64", "media_type": media_type,
            "data": base64.standard_b64encode(data).decode("ascii")}})

    # The engine runs the owner's workflow: topic check (off-topic gets a fixed Bangla line and
    # nothing is stored), state note, AI reply, rule check, evidence. Everything is saved only
    # after the AI answered, so a failed turn can simply be sent again.
    # In a worker thread: the AI answer takes 10-30 s, and run directly here it would freeze the
    # whole app for every other technician until it is done.
    try:
        shown, off_topic = await run_in_threadpool(engine.handle_message, case, text, content, filled)
    except ai.AIError as e:
        raise HTTPException(502, str(e))
    return {"messages": shown, "off_topic": off_topic}


class Answer(BaseModel):
    value: str = ""
    values: list[str] = []  # a card: one answer for each of its questions


@app.post("/api/cases/{case_id}/answer", dependencies=[Depends(own_case)])
def answer(case_id: str, body: Answer):
    """The tap answer (Yes / No / a number / Done / Problem / can't answer) to the ask on screen, or
    all answers of a card. The app asks the next questions itself, or calls the AI when needed."""
    case = _open_case(case_id)
    if case["status"] != "open":
        raise HTTPException(400, t("কেসটি শেষ করা হয়েছে।", "This case is finished."))
    try:
        return {"messages": engine.handle_answer(case, body.values or body.value)}
    except engine.AnswerError as e:
        raise HTTPException(400, str(e))
    except ai.AIError as e:
        raise HTTPException(502, str(e))


class Result(BaseModel):
    result: str
    values: list[str | None] = []  # the solution's steps: one answer each, null = not marked


def _solved_status(case):
    """The module's own status for "solved" (generator: resolved), "" for a module without them."""
    return next((s["value"] for s in modules.get(case.get("module")).get("case_statuses", []) if s.get("fixed") == "yes"), "")


def _after_solved(case):
    """In the background, so the technician does not wait: the case's experience, then its summary."""
    try:
        engine.on_feedback(case, "yes", "")
        db.save_summary(case["id"], ai.summarize(case, db.get_messages(case["id"])))
    except Exception as e:  # noqa: BLE001: the case itself is saved
        print(f"summary after 'Problem Solved' failed: {e}")


@app.post("/api/cases/{case_id}/result", dependencies=[Depends(own_case)])
def solution_result(case_id: str, body: Result, background: BackgroundTasks):
    """Problem Solved / Not Solved / New Error under the solution. Solved saves and closes the case at
    once (client's rule: no question about saving); the rating comes after it, with /feedback."""
    case = _open_case(case_id)
    if case["status"] != "open":
        raise HTTPException(400, t("কেসটি শেষ করা হয়েছে।", "This case is finished."))
    try:
        shown, solved = engine.handle_result(case, body.result, [v and v[:500] for v in body.values[:20]])
    except engine.AnswerError as e:
        raise HTTPException(400, str(e))
    except ai.AIError as e:
        raise HTTPException(502, str(e))
    if solved:
        db.save_feedback(case_id, "yes", "", "", "", "", _solved_status(case), "yes")
        db.close_case(case_id, "")
        background.add_task(_after_solved, case)
    return {"messages": shown, "solved": solved}


@app.post("/api/cases/{case_id}/escalation", dependencies=[Depends(own_case)])
def escalation(case_id: str):
    """Draft of the English report and support email to the manufacturer (client's stage 11).
    Only a draft: the technician reads, edits and sends it from their own phone."""
    case = _open_case(case_id)
    try:
        return engine.escalation(case)
    except ai.AIError as e:
        raise HTTPException(502, str(e))


@app.post("/api/cases/{case_id}/continue", dependencies=[Depends(own_case)])
def continue_case(case_id: str):
    """Retry: send tap answers whose AI call failed."""
    case = _open_case(case_id)
    try:
        return {"messages": engine.continue_case(case)}
    except engine.AnswerError as e:
        raise HTTPException(400, str(e))
    except ai.AIError as e:
        raise HTTPException(502, str(e))


@app.get("/api/cases/{case_id}/messages/{message_id}/photos/{n}", dependencies=[Depends(own_case)])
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


@app.post("/api/cases/{case_id}/close", dependencies=[Depends(own_case)])
def close_case(case_id: str):
    case = _open_case(case_id)
    if case["status"] == "closed" and case["summary"]:
        return {"summary": case["summary"]}
    history = db.get_messages(case_id)
    if not history:
        raise HTTPException(400, t("এখনো সারাংশ করার মতো কিছু নেই।", "There is nothing to summarise yet."))
    try:
        summary = ai.summarize(case, history)
    except ai.AIError as e:
        raise HTTPException(502, str(e))
    db.close_case(case_id, summary)
    engine.on_close(case)  # experience record; a cause the saved tree lacked -> new tree version
    return {"summary": summary}


@app.post("/api/cases/{case_id}/reopen", dependencies=[Depends(own_case)])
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
    rating: int = 0      # 1 to 5 stars for the solution
    real_cause: str = ""
    # The form no longer asks about wrong/unsafe advice (Nahid's decision). Kept optional so the
    # database and older feedback rows stay as they are.
    bad_advice: str = ""
    bad_advice_details: str = ""
    comments: str = ""


@app.post("/api/cases/{case_id}/feedback", dependencies=[Depends(own_case)])
def feedback(case_id: str, body: Feedback):
    case = _open_case(case_id)
    fixed = body.fixed
    statuses = {s["value"]: s for s in modules.get(case.get("module")).get("case_statuses", [])}
    if statuses:  # G9: the module's own statuses; "fixed" (yes / partly / no) follows from them
        if fixed == "yes" and not body.status:
            body.status = _solved_status(case)
        if body.status not in statuses:
            raise HTTPException(400, t("কেসের অবস্থা বাছুন।", "Choose the case status."))
        fixed = statuses[body.status].get("fixed", "no")
        if fixed == "yes" and body.verified != "yes":
            fixed = "partly"  # not tested after the repair: not counted as solved for learning
    if fixed not in ("yes", "partly", "no") or body.bad_advice not in ("", "no", "wrong", "unsafe"):
        raise HTTPException(400, t("উত্তর বাছুন।", "Choose an answer."))
    db.save_feedback(case_id, fixed, body.real_cause.strip()[:2000], body.bad_advice,
                     body.bad_advice_details.strip()[:2000], body.comments.strip()[:2000],
                     body.status if statuses else "", body.verified if body.verified in ("yes", "no") else "",
                     min(max(body.rating, 0), 5))
    if body.new_method.strip():  # G9b: waits for a person's approval on /admin/findings
        db.add_field_finding(case.get("module") or "lift", case_id, engine._machine_name(case),
                             body.new_method.strip())
    try:
        engine.on_feedback(case, fixed, body.real_cause.strip()[:2000])
    except Exception as e:  # noqa: BLE001: the feedback itself is saved; learning can wait
        print(f"learning from feedback failed: {e}")
    return {"ok": True}


@app.get("/api/cases/{case_id}/report", dependencies=[Depends(own_case)])
def case_report(case_id: str):
    """G9: the printable case report (closure or unresolved problem report), made from the case
    record without an AI call. The phone shows it in a new window: Print → Save as PDF."""
    return {"html": report.case_report(_open_case(case_id))}


@app.get("/report/{case_id}", response_class=HTMLResponse, dependencies=[Depends(own_case)])
def case_report_page(case_id: str):
    """The same report as a real page that the phone opens straight away in a new tab (Nahid,
    16 Dec: on iPhone the old way, a blank tab filled in later, ended on the start screen)."""
    return report.case_report(_open_case(case_id))


# ---------- Manual pages for technicians: tap a reference to check the manual ----------

@app.get("/api/manual/{equipment_id}/page", dependencies=[Depends(current_user)])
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


@app.post("/api/manual/{equipment_id}/highlight", dependencies=[Depends(current_user)])
def manual_highlight(equipment_id: str, body: HighlightRequest):
    """Where on the page the AI's step is (best word match), plus whether a Bangla page exists."""
    return {
        "boxes": manuals.highlight(equipment_id, body.doc, body.lang, body.page, body.text[:1000]),
        "has_bangla": manuals.page_image(equipment_id, body.doc, "bn", body.page) is not None,
    }


# ---------- Admin: list cases and feedback, download as CSV ----------

@app.get("/admin", response_class=HTMLResponse, dependencies=[Depends(check_admin)])
def admin():
    """The overview: what needs the admin, and every admin page."""
    rows, n = db.list_cases_with_feedback(), admin_ui.waiting()
    tile = lambda url, number, name, alert=False: f'<a href="{url}"{" class=alert" if alert else ""}><b>{number}</b>{name}</a>'
    body = '<div class="tiles">' + tile("/admin/users", n, t("অপেক্ষায় আছেন", "waiting for you"), n > 0) + tile(
        "/admin/cases", len(rows), t("কেস", "cases")) + tile("/admin/cases?show=open", sum(r["status"] == "open" for r in rows), t("চলছে", "open")) + tile(
        "/admin/cases?show=yes", sum(r["fixed"] == "yes" for r in rows), t("সমাধান হয়েছে", "solved")) + "</div>"
    for title, items in admin_ui.sections():
        body += f'<h2>{title}</h2><div class="menu">' + "".join(
            f'<a href="{url}">{admin_ui.icon(ic)}<span><b>{name}</b><small>{what}</small></span>'
            + (f'<span class="count">{n}</span>' if key == "users" and n else "") + admin_ui.icon("next") + "</a>"
            for key, url, ic, name, what in items) + "</div>"
    return admin_ui.page(t("ওভারভিউ", "Overview"), body, "home", back="/")


@app.get("/admin/cases", response_class=HTMLResponse, dependencies=[Depends(check_admin)])
def admin_cases(user: int = 0, show: str = "", q: str = "", start: int = 0):
    """All cases, or one user's (?user=, from the user page), newest first, 50 at a time."""
    from urllib.parse import urlencode
    e, chip = admin_ui.e, admin_ui.chip
    rows = [r for r in db.list_cases_with_feedback() if not user or r["user_id"] == user]
    groups = {"": rows, "open": [r for r in rows if r["status"] == "open"], "yes": [r for r in rows if r["fixed"] == "yes"],
              "no": [r for r in rows if r["fixed"] in ("no", "partly")]}
    names = {"": t("সব", "All"), "open": t("চলছে", "Open"), "yes": t("সমাধান হয়েছে", "Solved"), "no": t("হয়নি / আংশিক", "Not or partly")}
    words = q.strip().lower()
    chosen = [r for r in groups.get(show, rows) if not words or any(
        words in str(r[k] or "").lower() for k in ("id", "site", "technician", "equipment_name", "unit_id", "real_cause", "summary"))]
    address = lambda **new: "/admin/cases?" + urlencode({k: v for k, v in {"user": user, "show": show, "q": q, **new}.items() if v})
    result = {"yes": (t("সমাধান হয়েছে", "Solved"), "good"), "partly": (t("আংশিক", "Partly"), "warn"), "no": (t("সমাধান হয়নি", "Not solved"), "bad")}
    start, cards = max(start, 0), ""
    for r in chosen[start:start + 50]:
        state = chip(*result[r["fixed"]]) if r["fixed"] in result else chip(t("চলছে", "Open"), "info") if r["status"] == "open" else chip(t("শেষ", "Finished"))
        facts = [(t("রেটিং", "Rating"), "★" * (r["rating"] or 0) + "☆" * (5 - r["rating"]) if r["rating"] else ""), (t("আসল কারণ", "Real cause"), r["real_cause"]), (t("মন্তব্য", "Comments"), r["comments"]),
                 (t("ভুল বা বিপজ্জনক পরামর্শ (পুরোনো ফর্ম)", "Wrong or unsafe advice (old form)"),
                  " ".join(filter(None, (r["bad_advice"], r["bad_advice_details"]))))]
        cards += (f'<details class="card fold"><summary><div><h3>{e(r["site"] or "-")} {state}</h3>'
                  f'<p class="meta">{e(r["unit_id"] or r["equipment_name"])} · {e(r["technician"] or "-")} · {e(r["created_at"][:10])} · '
                  f'{e(r["message_count"])} {t("বার্তা", "messages")}</p></div></summary><dl class="facts">'
                  + "".join(f"<dt>{k}</dt><dd>{e(v)}</dd>" for k, v in facts if v)
                  + f'<dt>{t("কেস", "Case")}</dt><dd>{e(r["id"])}</dd></dl>'
                  + (f"<pre>{e(r['summary'])}</pre>" if r["summary"] else "")
                  + f'<div class="buttons"><a class="btn" data-window href="/report/{e(r["id"])}">📄 {t("রিপোর্ট / PDF", "Report / PDF")}</a></div></details>')
    who = accounts.get_user(user) if user else None
    body = (admin_ui.note(f'{t("ইউজার", "User")}: <b>{e(who["name"])}</b> · <a href="/admin/cases">{t("সবার কেস দেখুন", "Show everybody")}</a>') if who else "") + f"""
<form class="search" method="get">{f'<input type="hidden" name="user" value="{user}">' if user else ''}<input name="q" type="search" value="{e(q)}" placeholder="{t('প্রজেক্ট, টেকনিশিয়ান, কারণ…', 'Project, technician, cause…')}" aria-label="{t('খুঁজুন', 'Search')}">
<button aria-label="{t('খুঁজুন', 'Search')}">{admin_ui.icon('search')}</button></form>"""
    body += admin_ui.filters([(address(show=k), names[k], len(v), k == show) for k, v in groups.items()])
    body += cards or admin_ui.empty(t("কোনো কেস নেই।", "No cases."))
    older = f'<a class="btn" href="{e(address(start=start + 50))}">{t("আরও পুরোনো", "Older")} →</a>' if len(chosen) > start + 50 else "<span></span>"
    newer = f'<a class="btn" href="{e(address(start=max(start - 50, 0)))}">← {t("নতুন", "Newer")}</a>' if start else "<span></span>"
    return admin_ui.page(t("কেস", "Cases"), body + f'<div class="pages">{newer}{older}</div>', "cases",
                         back="/admin/users" if user else "/admin", action=f'<a class="btn" href="/admin/cases.csv">{admin_ui.icon("data")}CSV</a>')


@app.get("/admin/data", response_class=HTMLResponse, dependencies=[Depends(check_admin)])
def admin_data():
    return _data_page()


def _data_page(message="", ok=True):
    return admin_ui.page(t("ডেটা ও ব্যাকআপ", "Data and backup"), (admin_ui.note(message, "good" if ok else "bad") if message else "") + f"""
<div class="card"><h3>{t('এক্সপোর্ট', 'Export')}</h3><p class="meta">{t('এক ফাইলে ডেটাবেস, কেস এবং যেগুলোর সমাধান হয়নি সেগুলো test case হিসেবে। অ্যাকাউন্ট ও পাসওয়ার্ড এতে থাকে না।',
 'One file with the database, the cases, and the unsolved cases as test cases. Accounts and passwords are not in it.')}</p>
<div class="buttons"><a class="btn go" href="/admin/export.zip">{admin_ui.icon('data')}{t('সব ডেটা নামান', 'Download all data')}</a>
<a class="btn" href="/admin/cases.csv">{t('শুধু কেস (Excel / CSV)', 'Only the cases (Excel / CSV)')}</a></div></div>
<form class="card" method="post" enctype="multipart/form-data" action="/admin/import"><h3>{t('ইমপোর্ট', 'Import')}</h3>
<p class="meta">{t('অন্য কম্পিউটারের export zip এখানে যোগ করুন: কেস, problem tree, অভিজ্ঞতা, knowledge, জেনারেটরের record। এখানকার কিছু মুছে যায় না, আর আগে একটি backup রাখা হয়।',
 "Add another computer's export zip: cases, problem trees, experience, knowledge, generator records. Nothing here is deleted, and a backup is made first.")}</p>
<label>{t('ফাইল', 'File')}<input type="file" name="file" accept=".zip,.sqlite3" required></label>
<button data-wait="{t('যোগ হচ্ছে…', 'Adding…')}">{t('ইমপোর্ট করুন', 'Import')}</button></form>""", "data")


def _cases_csv():
    rows = db.list_cases_with_feedback()
    buf = io.StringIO()
    fields = ["id", "created_at", "equipment_name", "site", "technician", "status", "message_count",
              "fixed", "real_cause", "bad_advice", "bad_advice_details", "comments", "rating", "summary"]
    w = csv.DictWriter(buf, fieldnames=fields, extrasaction="ignore")
    w.writeheader()
    w.writerows(rows)
    return "\ufeff" + buf.getvalue()  # BOM so Excel shows Bangla correctly


@app.post("/admin/import", response_class=HTMLResponse, dependencies=[Depends(check_admin)])
async def admin_import(file: UploadFile = File(...)):
    """Merge another computer's "Export data" zip into this database (app/merge.py)."""
    import html
    with tempfile.NamedTemporaryFile(delete=False, suffix=".zip") as tmp:
        tmp.write(await file.read())
    try:
        counts = await run_in_threadpool(merge.merge_file, tmp.name)
        text = ", ".join(f"{v} {k}" for k, v in counts.items() if v) or t("নতুন কিছু নেই (আগেই যোগ করা আছে)", "nothing new (already merged)")
        ok = True
    except Exception as e:  # noqa: BLE001: shown to the admin; this database is unchanged
        text, ok = t(f"ইমপোর্ট হয়নি, কিছুই বদলায়নি: {e}", f"Import failed, nothing was changed: {e}"), False
    finally:
        Path(tmp.name).unlink(missing_ok=True)
    backup = t("আগের ডেটাবেসের কপি data/backups/ ফোল্ডারে আছে।", "A copy of the database from before the import is in data/backups/.")
    return _data_page(f"<b>{t('ইমপোর্ট হয়েছে', 'Import done') if ok else t('ইমপোর্ট হয়নি', 'Import failed')}</b><br>{html.escape(text)}<br>{backup}", ok)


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
def admin_faults():
    """Each manual's fault code list, so a person can check it (workflows are not shown)."""
    e = lambda v: admin_ui.e(v or "")
    fault_html = ""
    for equipment_id, data in knowledge.fault_files():
        concepts = len({c.get("concept_id") for c in data["codes"]})
        flagged = sum(1 for c in data["codes"] if c.get("warnings"))
        rows = "".join(
            f"<tr class={'warn' if c.get('warnings') else ''}><td><b>{e(c['code'])}</b></td>"
            f"<td>{e(c['description'])}</td><td>{e(c.get('concept'))}<br><span class=small>{e(c.get('category'))}</span></td>"
            f"<td>{e(c['level'])}</td><td>{e(c['page'])}</td>"
            f"<td><details><summary><u>{len(c['causes'])} causes</u></summary><ol>"
            + "".join(f"<li>{'<b>Subcode ' + e(i['subcode']) + ':</b> ' if i['subcode'] else ''}"
                      f"{e(i['cause'])}<br><i>{e(i['solution'])}</i></li>" for i in c["causes"])
            + f"</ol></details></td><td>{e('; '.join(c.get('warnings') or []))}</td></tr>"
            for c in data["codes"]
        )
        fault_html += (
            f"<details class='card fold'><summary><div><h3>{e((manuals.get_equipment(equipment_id) or {}).get('name') or equipment_id)}"
            f" {admin_ui.chip('Checked: ' + data['checked'], 'good') if data['checked'] else admin_ui.chip('Not checked', 'warn')}</h3>"
            f"<p class=meta>{len(data['codes'])} codes, {concepts} fault names"
            f"{f', {flagged} need a closer look (yellow)' if flagged else ''}</p></div></summary>"
            f"<p class=meta>{e(data['manual'])}, pages {e(data['pages'][0])}-{e(data['pages'][1])}, made {e(data['made_at'])} by {e(data['model'])}</p>"
            "<div class=tablebox><table><thead><tr><th>Code</th><th>Description</th><th>Fault name (shared)</th><th>Level</th>"
            f"<th>Page</th><th>Causes and solutions</th><th>Check</th></tr></thead><tbody>{rows}</tbody></table></div></details>")
    return admin_ui.page("Fault codes", fault_html or admin_ui.empty("None yet: run scripts/extract_fault_codes.py for a manual."), "faults",
                         intro="The fault code list of each manual, so a person can check it against the pages.")


@app.get("/admin/trees", response_class=HTMLResponse, dependencies=[Depends(check_admin)])
def admin_trees():
    """Every saved tree version (where cases of a fault start) and what finished cases found.
    A bad learned version can be switched off: cases then start from the newest version that is on."""
    e = lambda v: admin_ui.e(v or "")
    experience = {}
    for r in db.list_experience():
        experience.setdefault(r["concept_id"], []).append(r)
    blocks, current = [], None
    for t in db.list_trees():
        if t["concept_id"] != current:
            current = t["concept_id"]
            rows = experience.get(current, [])
            solved = sum(1 for r in rows if r["result"] == "yes")
            blocks.append(f"<h2>{e(current)}</h2><p class=meta>{len(rows)} finished cases, {solved} solved.</p>")
        switch = admin_ui.button(f"/admin/trees/{t['id']}/active?on={0 if t['active'] else 1}", "Switch off" if t["active"] else "Switch on",
                                 "" if t["active"] else "go")
        causes = "".join(f"<li>{'&nbsp;&nbsp;' if c.get('parent') else ''}<b>{e(c['id'])}</b> {e(c['cause'])}"
                         f" <small>({e(c.get('source'))}; check: {e(c.get('check'))})</small></li>"
                         for c in t["causes"])
        opening = "".join(f"<li>{e(a['text'])} <small>({e(a['answer_type'])})</small></li>" for a in t["opening"])
        blocks.append(
            f"<details class='card fold {'' if t['active'] else 'off'}'><summary><div><h3>Version {t['version']} "
            f"{admin_ui.chip('On', 'good') if t['active'] else admin_ui.chip('Off')}</h3>"
            f"<p class=meta>{e(t['source'])} · {e(t['created_at'][:10])} · started {t['uses']} cases, {t['solved']} solved</p></div></summary>"
            f"<p class=meta>Made on {e(t['equipment_id'])}, case {e(t['case_id'] or '-')}</p>"
            f"<p><b>Opening questions</b> (asked first, in this order)</p><ol>{opening}</ol>"
            f"<p><b>Causes</b></p><ul>{causes}</ul><div class=buttons>{switch}</div></details>")
    exp = [[e(r["updated_at"][:10]), e(r["concept_id"]), e(r["fault_code"]), e("; ".join(c["cause"] for c in r["causes"])),
            f"<pre>{e(r['fix'])}</pre>" if r["fix"] else "", e(r["result"]), e(f"{r['real_cause'] or ''} {r['real_cause_id'] or ''}".strip())]
           for r in db.list_experience()]
    return admin_ui.page(
        "Problem trees", ("".join(blocks) or admin_ui.empty("None yet: a tree is saved the first time a fault is diagnosed."))
        + "<h2>Experience (finished cases)</h2>" + admin_ui.table(
            ["Updated", "Fault", "Code", "Cause found", "Steps done", "Solved?", "Technician's real cause"], exp), "trees",
        intro="Each fault's newest version that is ON is where its cases start: the same questions first, in order. A case that finds a "
              "new cause makes a new version. Nothing is deleted: switch a bad version off, and cases start from the newest one that is on.")


@app.get("/admin/tables", response_class=HTMLResponse, dependencies=[Depends(check_admin)])
def admin_tables():
    """The client's generic knowledge tables (physical, electrical, parts, other questions)."""
    e = lambda v: admin_ui.e(v or "")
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
        blocks.append(f"<h2>{e(mod.get('icon', ''))} {e(mod.get('name_en', mod['id']))}</h2>")
        for kind, title in titles.items():
            lines = [[e(r["subject"]), e(r["problem"]), e(r["check_how"]), e(r["solution"]), e(r["equipment_id"] or "any"), e(r["source"]),
                      e(r["updated_at"][:10])] for r in rows if r["kind"] == kind]
            blocks.append(f"<details class='card fold'><summary><h3>{e(title)} {admin_ui.chip(len(lines))}</h3></summary>" + admin_ui.table(
                ["Item / part / question", "Problem", "How to check", "Solution", "Equipment", "Source", "Updated"], lines, "Empty yet.") + "</details>")
    return admin_ui.page("Knowledge tables", "".join(blocks), "tables", intro="Filled from the manuals (fault code pages) and from solved cases. The AI "
                         "searches them together with the manual. What finished cases found is on the <a href='/admin/trees'>problem trees page</a>.")


@app.get("/admin/components", response_class=HTMLResponse, dependencies=[Depends(check_admin)])
def admin_components(module: str = "generator", status: str = ""):
    """The component records (G6): how each part works and how to test it, drafted by the AI as
    general knowledge. A person approves (VERIFIED) or rejects each one; the diagnosis AI sees the
    status. Editing a record's file makes it NEEDS REVIEW again."""
    from urllib.parse import quote
    e = lambda v: admin_ui.e(v or "")
    records = knowledge.components(module)
    counts = {k: sum(1 for r in records if r["status"] == k) for k in knowledge.COMPONENT_STATUS}
    shown = [r for r in records if not status or r["status"] == status]
    kinds = {"needs_review": "warn", "verified": "good", "rejected": "bad"}

    def test(t, title):
        return (f"<p><b>{title}</b> ({e(', '.join(t.get('tools', t.get('instruments', []))) or '-')})</p><ol>"
                + "".join(f"<li>{e(x)}</li>" for x in t.get("steps", []))
                + f"</ol><p>✓ PASS: {e(t.get('pass'))}<br>✗ FAIL means: {e(t.get('fail_means'))}</p>")

    blocks, system = [], None
    for r in shown:
        if r["system_title"] != system:
            system = r["system_title"]
            blocks.append(f"<h2>{e(system)}</h2>")
        act = lambda st, label, kind="": admin_ui.button(f"/admin/components/{quote(module)}/status", label, kind, comp_id=r["id"], status=st)
        note = r["review"]["note"] if r["review"] and r["status"] != "needs_review" else ""
        blocks.append(
            f"<details class='card fold'><summary><div><h3>{e(r['name'])} {admin_ui.chip(knowledge.COMPONENT_STATUS[r['status']], kinds[r['status']])}</h3>"
            f"{'<p class=meta>' + e(note) + '</p>' if note else ''}</div></summary>"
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
            f"<div class=buttons>{act('verified', '✓ Approve', 'go')}{act('rejected', 'Reject', 'danger')}{act('needs_review', 'Needs review')}</div>"
            "</details>")
    here = f"/admin/components?module={quote(module)}"
    tabs = admin_ui.filters([(here, "All", len(records), not status)] + [
        (f"{here}&status={k}", v.capitalize(), counts[k], k == status) for k, v in knowledge.COMPONENT_STATUS.items()])
    return admin_ui.page("Component records", tabs + ("".join(blocks) or admin_ui.empty("No records here.")), "components",
                         intro="How each part works and how to test it, drafted by the AI as general engineering knowledge. The diagnosis AI uses them "
                               "with their status; model-specific values always come from the manuals. Approve what is right, reject what is wrong. An "
                               "edited record file needs review again.")


@app.post("/admin/components/{module}/status", dependencies=[Depends(check_admin)])
def admin_component_status(module: str, comp_id: str = Form(...), status: str = Form(...),
                           note: str = Form("")):
    from urllib.parse import quote
    from fastapi.responses import RedirectResponse
    record = next((r for r in knowledge.components(module) if r["id"] == comp_id), None)
    if not record or status not in knowledge.COMPONENT_STATUS:
        raise HTTPException(404, "record not found")
    db.set_component_review(module, comp_id, status, record["hash"], note or f"{status} by admin")
    return RedirectResponse(f"/admin/components?module={quote(module)}", status_code=303)


@app.get("/admin/gaps", response_class=HTMLResponse, dependencies=[Depends(check_admin)])
def admin_gaps(status: str = "open"):
    """G8: facts about a machine the AI needed and could not find (the spec's knowledge gaps):
    the to-do list for the next manual research (docs/GENERATOR_MANUALS.md)."""
    e = lambda v: admin_ui.e(v or "")
    rows = db.list_knowledge_gaps(status=status or None)
    act = lambda g, st, label, kind="": "" if g["status"] == st else admin_ui.button(f"/admin/gaps/{g['id']}?status={st}", label, kind)
    lines = [[e(g["item"]), e(g["equipment"]), e(g["module"]), e(g["created_at"][:10]), e(g["case_id"]),
              act(g, "done", "✓ Found", "go") + act(g, "ignored", "Ignore") + act(g, "open", "Open again")] for g in rows]
    return admin_ui.page("Missing information", admin_ui.filters([(f"/admin/gaps?status={k}", name, None, k == status) for k, name in (
        ("open", "Open"), ("done", "Found"), ("ignored", "Ignored"), ("", "All"))]) + admin_ui.table(
        ["Missing", "Machine", "Module", "When", "Case", ""], lines), "gaps",
        intro="Facts about a machine that MAD AI needed in a case and could not find in its manuals or knowledge. Find the document, add it, then mark the line as found.")


@app.get("/admin/findings", response_class=HTMLResponse, dependencies=[Depends(check_admin)])
def admin_findings(status: str = "open"):
    """G9b: checking methods technicians found (spec Part 19.2). Approved ones become knowledge
    ("method" rows) that the AI finds with search_knowledge, marked as field experience."""
    e = lambda v: admin_ui.e(v or "")
    rows = db.list_field_findings(status or None)
    act = lambda f, st, label, kind: "" if f["status"] == st else admin_ui.button(f"/admin/findings/{f['id']}?status={st}", label, kind)
    lines = [[e(f["text"]), e(f["equipment"]), e(f["module"]), e(f["created_at"][:10]), e(f["case_id"]), admin_ui.chip(f["status"]),
              act(f, "approved", "✓ Approve", "go") + act(f, "rejected", "Reject", "danger")] for f in rows]
    return admin_ui.page("New methods", admin_ui.filters([(f"/admin/findings?status={k}", name, None, k == status) for k, name in (
        ("open", "Open"), ("approved", "Approved"), ("rejected", "Rejected"), ("", "All"))]) + admin_ui.table(
        ["Method", "Machine", "Module", "When", "Case", "Status", ""], lines), "findings",
        intro="Checking methods technicians found. They are not verified knowledge until a person checks them (safe? for which models?). The AI uses approved "
              "ones as field experience, never as manufacturer facts.")


@app.post("/admin/findings/{finding_id}", dependencies=[Depends(check_admin)])
def admin_finding_status(finding_id: int, status: str = "approved"):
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
    return RedirectResponse("/admin/findings", status_code=303)


@app.get("/admin/units", response_class=HTMLResponse, dependencies=[Depends(check_admin)])
def admin_units(module: str = "generator"):
    """Every machine of a module by project (the office's overview): its record, number of
    cases, the part manuals that fit it, and its maintenance (overdue / due soon / no record)."""
    e = lambda v: admin_ui.e(v or "")
    units = db.list_units(module)
    by_project = {}
    for u in units:
        by_project.setdefault(u["project"] or "-", []).append(u)
    blocks = []
    for project, rows in sorted(by_project.items()):
        blocks.append(f"<h2>{e(project)}</h2>")
        for u in rows:
            m = maintenance.summary(module, u)
            labels = modules.field_labels(module)
            record = "".join(f"<dt>{e(labels.get(k, k))}</dt><dd>{e(v['value'])}{'' if v.get('source') == 'form' else t(' (টেকনিশিয়ানের কথা)', ' (technician)')}</dd>"
                             for k, v in u["record"].items())
            parts = ", ".join((manuals.get_equipment(i) or {}).get("name", i) for i in manuals.component_matches(module, u["record"]))
            chips = (admin_ui.chip(f"🔧 {m['overdue']} " + t("সময় পার", "overdue"), "bad") if m["overdue"] else "") + (
                admin_ui.chip(f"🔧 {m['soon']} " + t("শীঘ্রই", "due soon"), "warn") if m["soon"] else "")
            missing = (f"{m['never']} " + t("সার্ভিসের রেকর্ড নেই", "never recorded") + (f" · {m['unknown']} " + t("ঘণ্টা জানা নেই", "hours not recorded") if m["unknown"] else "")
                       if m["schedules"] else t("এই ইঞ্জিনের সূচি নেই", "no schedule for this engine"))
            blocks.append(f"<details class='card fold'><summary><div><h3>{e(u['unit_id'])} {e(u['name'])} {chips}</h3>"
                          f"<p class=meta>{t('কেস', 'Cases')}: {u['cases']} · {t('রেকর্ড', 'record')}: {len(u['record']) or t('খালি', 'empty')}</p></div></summary>"
                          f"<dl class=facts>{record}<dt>{t('মানানসই ম্যানুয়াল', 'Manuals that fit')}</dt><dd>{e(parts) or '-'}</dd>"
                          f"<dt>{t('রক্ষণাবেক্ষণ', 'Maintenance')}</dt><dd>{missing}</dd></dl></details>")
    return admin_ui.page(t("জেনারেটর", "Generators"), "".join(blocks) or admin_ui.empty(t("এখনো কোনো জেনারেটর নেই।", "No generators yet.")), "units",
                         intro=t("প্রজেক্ট অনুযায়ী সব জেনারেটর। রেকর্ড অ্যাপে লেখা হয়: শুরুর পাতা → Product Number → রেকর্ড।",
                                 "Every generator by project. Records are edited in the app: start screen → Product Number → Record."))


@app.get("/admin/maintenance", response_class=HTMLResponse, dependencies=[Depends(check_admin)])
def admin_maintenance(module: str = "generator"):
    """M1: the maintenance schedules (files in modules/<module>/maintenance/), each with its tasks,
    source and review status. Approve or reject; an edited file needs review again."""
    from urllib.parse import quote
    e = lambda v: admin_ui.e(v or "")
    blocks = []
    for s in maintenance.schedules(module):
        act = lambda st, label, kind="": admin_ui.button(f"/admin/maintenance/{quote(module)}/status", label, kind, schedule_id=s["id"], status=st)
        lines = [[e(task.get(k)) for k in ("item", "operation", "hours", "months", "materials", "page")] for task in s.get("tasks", [])]
        kind = {"needs_review": "warn", "verified": "good", "rejected": "bad"}[s["status"]]
        blocks.append(f"<details class='card fold'><summary><div><h3>{e(s.get('title', s['id']))} {admin_ui.chip(knowledge.COMPONENT_STATUS[s['status']], kind)}"
                      f"{admin_ui.chip('Client policy, not the maker', 'info') if s.get('policy') else ''}</h3><p class=meta>{len(lines)} tasks</p></div></summary>"
                      f"<p class=meta>Fits: {e(json.dumps(s.get('match', [])))}<br>Source: {e(s.get('source'))}<br>"
                      f"File: modules/{e(module)}/maintenance/{e(s['id'])}.json</p>"
                      + admin_ui.table(["Item", "Operation", "Hours", "Months", "Materials", "Page"], lines)
                      + f"<div class=buttons>{act('verified', '✓ Approve', 'go')}{act('rejected', 'Reject', 'danger')}{act('needs_review', 'Needs review')}</div></details>")
    return admin_ui.page("Maintenance schedules", "".join(blocks) or admin_ui.empty("No schedules yet: scripts/extract_maintenance.py makes one from an engine manual."),
                         "maintenance", intro="Each schedule is copied from the maker's document for that engine, never a universal interval. Compare it with the manual pages, then approve.")


@app.post("/admin/maintenance/{module}/status", dependencies=[Depends(check_admin)])
def admin_maintenance_status(module: str, schedule_id: str = Form(...), status: str = Form(...)):
    from urllib.parse import quote
    from fastapi.responses import RedirectResponse
    s = next((x for x in maintenance.schedules(module) if x["id"] == schedule_id), None)
    if not s or status not in knowledge.COMPONENT_STATUS:
        raise HTTPException(404, "schedule not found")
    db.set_component_review(module, f"maintenance:{schedule_id}", status, s["hash"], f"{status} by admin")
    return RedirectResponse(f"/admin/maintenance?module={quote(module)}", status_code=303)


@app.post("/admin/gaps/{gap_id}", dependencies=[Depends(check_admin)])
def admin_gap_status(gap_id: int, status: str = "done"):
    from urllib.parse import quote
    from fastapi.responses import RedirectResponse
    if status not in ("open", "done", "ignored") or not db.set_knowledge_gap(gap_id, status):
        raise HTTPException(404, "not found")
    return RedirectResponse("/admin/gaps", status_code=303)


@app.post("/admin/trees/{tree_id}/active", dependencies=[Depends(check_admin)])
def admin_tree_active(tree_id: int, on: int = 0):
    from urllib.parse import quote
    from fastapi.responses import RedirectResponse
    if not db.set_tree_active(tree_id, bool(on)):
        raise HTTPException(404, "tree not found")
    return RedirectResponse("/admin/trees", status_code=303)


@app.get("/admin/export.zip", dependencies=[Depends(check_admin)])
def admin_export():
    """One file with everything, for sending to the MAD AI team."""
    buf = io.BytesIO()
    with tempfile.TemporaryDirectory() as tmp, zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        dbfile = Path(tmp) / "mad_ai.sqlite3"
        db.backup_to(dbfile)
        accounts.strip_private(dbfile)  # accounts and passwords never leave this computer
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
