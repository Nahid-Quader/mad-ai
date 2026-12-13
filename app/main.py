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
from fastapi.responses import FileResponse, HTMLResponse, Response, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from . import ai, config, db, engine, knowledge, manuals

app = FastAPI(title="MAD AI prototype")
db.init()
for _warning in knowledge.load_workflows():  # new workflow files become new versions
    print(f"WORKFLOW WARNING: {_warning}")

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
    return {"access_code_required": bool(config.ACCESS_CODE), "mock": config.MOCK_AI}


@app.get("/api/equipment", dependencies=[Depends(check_access)])
def equipment():
    return manuals.list_equipment()


class NewCase(BaseModel):
    equipment_id: str
    site: str = ""
    technician: str = ""


@app.post("/api/cases", dependencies=[Depends(check_access)])
def new_case(body: NewCase):
    eq = manuals.get_equipment(body.equipment_id)
    if not eq:
        raise HTTPException(400, "unknown equipment")
    case_id = db.create_case(eq["id"], eq["name"], body.site.strip()[:200],
                             body.technician.strip()[:100])
    return {"case_id": case_id}


@app.get("/api/cases/{case_id}", dependencies=[Depends(check_access)])
def get_case(case_id: str):
    case = _open_case(case_id)
    ratings = db.get_ratings(case_id)
    msgs = [
        {"id": m["id"], "role": m["role"], "text": m["display_text"], "citations": m["citations"],
         "photo_count": m["photo_count"], "rating": ratings.get(m["id"]),
         "ask": m["meta"].get("ask"), "ai": m["role"] == "assistant" and not m["local"]}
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
    try:
        shown, off_topic = engine.handle_message(case, text, content)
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


class Rating(BaseModel):
    rating: str
    comment: str = ""
    correct_answer: str = ""


@app.post("/api/cases/{case_id}/messages/{message_id}/rating", dependencies=[Depends(check_access)])
def rate_answer(case_id: str, message_id: int, body: Rating):
    """The technician's 👍 / 👎 on one AI answer (for 👎: what was wrong and the right answer)."""
    _open_case(case_id)
    if body.rating not in ("good", "bad"):
        raise HTTPException(400, "invalid rating")
    if not any(m["id"] == message_id and m["role"] == "assistant" and not m["hidden"]
               and not m["local"] for m in db.get_messages(case_id)):
        raise HTTPException(404, "answer not found")
    db.save_rating(case_id, message_id, body.rating, body.comment.strip()[:2000],
                   body.correct_answer.strip()[:4000])
    return {"ok": True}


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
    return {"summary": summary}


class Feedback(BaseModel):
    fixed: str
    real_cause: str = ""
    # The form no longer asks about wrong/unsafe advice (Nahid's decision). Kept optional so the
    # database and older feedback rows stay as they are.
    bad_advice: str = ""
    bad_advice_details: str = ""
    comments: str = ""


@app.post("/api/cases/{case_id}/feedback", dependencies=[Depends(check_access)])
def feedback(case_id: str, body: Feedback):
    _open_case(case_id)
    if body.fixed not in ("yes", "partly", "no") or body.bad_advice not in ("", "no", "wrong", "unsafe"):
        raise HTTPException(400, "invalid answer")
    db.save_feedback(case_id, body.fixed, body.real_cause.strip()[:2000], body.bad_advice,
                     body.bad_advice_details.strip()[:2000], body.comments.strip()[:2000])
    return {"ok": True}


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
    answers = _rated_answers()
    good = sum(1 for a in answers if a["rating"] == "good")
    bad = [a for a in answers if a["rating"] == "bad"]
    e = lambda v: html.escape(str(v or ""))
    bad_rows = "".join(
        f"<tr><td>{e(a['rated_at'][:16])}</td><td>{e(a['problem'])}</td>"
        f"<td><pre>{e(a['ai_answer'])}</pre></td><td>{e(a['technician_comment'])}</td>"
        f"<td>{e(a['solution'])}</td></tr>"
        for a in bad
    ) or "<tr><td colspan=5>None yet.</td></tr>"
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
 one file with the database, the cases and the rated answers as test cases.</p>
<p><a href="/admin/faults?code={e(code)}">Fault codes from the manuals</a></p>
<p>{len(rows)} cases, {rated} with feedback: {fixed} fixed. Answers rated: {good} 👍, {len(bad)} 👎.
 <a href="/admin/cases.csv?code={e(code)}">Download CSV</a></p>
<table><tr><th>Started (UTC)</th><th>Equipment</th><th>Site</th><th>Technician</th><th>Msgs</th>
<th>Status</th><th>Fixed?</th><th>Real cause</th><th>Wrong/unsafe advice (old form)</th><th>Comments</th><th>Summary</th></tr>
{trs}</table>
<h2>👎 Answers technicians marked as bad</h2>
<table><tr><th>When (UTC)</th><th>Question</th><th>AI answer</th><th>What was wrong</th><th>Right answer</th></tr>
{bad_rows}</table>"""


def _cases_csv():
    rows = db.list_cases_with_feedback()
    buf = io.StringIO()
    fields = ["id", "created_at", "equipment_name", "site", "technician", "status", "message_count",
              "fixed", "real_cause", "bad_advice", "bad_advice_details", "comments", "summary"]
    w = csv.DictWriter(buf, fieldnames=fields, extrasaction="ignore")
    w.writeheader()
    w.writerows(rows)
    return "\ufeff" + buf.getvalue()  # BOM so Excel shows Bangla correctly


@app.get("/admin/cases.csv", dependencies=[Depends(check_admin)])
def admin_csv():
    data = _cases_csv()
    return StreamingResponse(iter([data]), media_type="text/csv; charset=utf-8",
                             headers={"Content-Disposition": "attachment; filename=mad-ai-cases.csv"})


def _rated_answers():
    """Every rated answer as a test case: the technician's question, the conversation before it,
    the AI's answer and the rating. Same shape as tests/cases.json (extra fields are ignored)."""
    out, visible = [], {}
    for r in db.list_ratings():
        msgs = visible.setdefault(r["case_id"], [m for m in db.get_messages(r["case_id"])
                                                 if not m["hidden"]])
        i = next((n for n, m in enumerate(msgs) if m["id"] == r["message_id"]), None)
        q = next((n for n in range(i - 1, -1, -1) if msgs[n]["role"] == "user"), None) if i else None
        if q is None:
            continue
        out.append({
            "id": f"rated-{r['message_id']}", "type": "fault", "fault_code": "",
            "problem": msgs[q]["display_text"] or "(photo sent without text)",
            "photos": msgs[q]["photo_count"],
            "history": [{"role": m["role"], "text": m["display_text"] or "(photo sent without text)",
                         "photos": m["photo_count"]} for m in msgs[:q]],
            "root_cause": "", "must_not": "",
            "rating": r["rating"], "technician_comment": r["comment"] or "",
            "solution": r["correct_answer"] or "",  # the right answer, same field as the test-case form
            "ai_answer": msgs[i]["display_text"], "equipment_id": r["equipment_id"],
            "case_id": r["case_id"], "rated_at": r["created_at"],
        })
    return out


EXPORT_README = """MAD AI data export
- mad_ai.sqlite3: the whole database (cases, every message with photos, summaries, feedback, ratings)
- cases.csv: one row per case (opens in Excel)
- rated_answers.json: every answer a technician rated, with the conversation before it
- new_test_cases.json: only the answers rated bad, ready to add to tests/cases.json
  ("solution" is the technician's right answer, "technician_comment" what was wrong)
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


@app.get("/admin/export.zip", dependencies=[Depends(check_admin)])
def admin_export():
    """One file with everything, for sending to the MAD AI team."""
    answers = _rated_answers()
    buf = io.BytesIO()
    with tempfile.TemporaryDirectory() as tmp, zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        dbfile = Path(tmp) / "mad_ai.sqlite3"
        db.backup_to(dbfile)
        z.write(dbfile, "mad_ai.sqlite3")
        z.writestr("cases.csv", _cases_csv())
        z.writestr("rated_answers.json", json.dumps(answers, ensure_ascii=False, indent=1))
        z.writestr("new_test_cases.json", json.dumps([a for a in answers if a["rating"] == "bad"],
                                                     ensure_ascii=False, indent=1))
        z.writestr("README.txt", EXPORT_README)
    name = time.strftime("mad-ai-export-%Y%m%d-%H%M.zip")
    return Response(buf.getvalue(), media_type="application/zip",
                    headers={"Content-Disposition": f"attachment; filename={name}"})
