"""MAD AI prototype web server."""

import base64
import csv
import io
import secrets

from fastapi import Depends, FastAPI, File, Form, Header, HTTPException, UploadFile
from fastapi.responses import FileResponse, HTMLResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from . import ai, config, db, manuals

app = FastAPI(title="MAD AI prototype")
db.init()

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
    msgs = [
        {"role": m["role"], "text": m["display_text"], "citations": m["citations"],
         "photo_count": m["photo_count"]}
        for m in db.get_messages(case_id) if not m["hidden"]
    ]
    return {"case": case, "messages": msgs}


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

    # Off-topic (religion, politics, ...): answer with a fixed Bangla line and store nothing,
    # so the message never reaches the diagnosis AI and does not clutter the case.
    history = db.get_messages(case_id)
    last_reply = next((m["display_text"] for m in reversed(history)
                       if m["role"] == "assistant" and not m["hidden"]), "")
    if not ai.check_topic(last_reply, text):
        return {"text": ai.OFF_TOPIC_REPLY, "citations": [], "off_topic": True}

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
    content.append({"type": "text", "text": text or "(photo sent without text)"})

    history.append({"role": "user", "api_content": content, "display_text": text,
                    "photo_count": len(photos), "citations": []})
    try:
        turn, reply, citations, model, usage = ai.diagnose(case, history)
    except ai.AIError as e:
        raise HTTPException(502, str(e))

    # Save everything only after the AI answered, so a failed turn can simply be retried.
    # The AI's manual look-ups are stored (hidden) because later turns must resend them unchanged.
    db.add_message(case_id, "user", content, text, photo_count=len(photos))
    for step in turn[:-1]:
        db.add_message(case_id, step["role"], step["content"], "", hidden=True)
    db.add_message(case_id, "assistant", turn[-1]["content"], reply, citations,
                   model=model, usage=usage)
    return {"text": reply, "citations": citations}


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
.wrong{{background:#ffe9c7}}pre{{white-space:pre-wrap;max-width:420px}}</style>
<h1>MAD AI cases</h1>
<p>{len(rows)} cases, {rated} with feedback: {fixed} fixed.
 <a href="/admin/cases.csv?code={e(code)}">Download CSV</a></p>
<table><tr><th>Started (UTC)</th><th>Equipment</th><th>Site</th><th>Technician</th><th>Msgs</th>
<th>Status</th><th>Fixed?</th><th>Real cause</th><th>Wrong/unsafe advice (old form)</th><th>Comments</th><th>Summary</th></tr>
{trs}</table>"""


@app.get("/admin/cases.csv", dependencies=[Depends(check_admin)])
def admin_csv():
    rows = db.list_cases_with_feedback()
    buf = io.StringIO()
    fields = ["id", "created_at", "equipment_name", "site", "technician", "status", "message_count",
              "fixed", "real_cause", "bad_advice", "bad_advice_details", "comments", "summary"]
    w = csv.DictWriter(buf, fieldnames=fields, extrasaction="ignore")
    w.writeheader()
    w.writerows(rows)
    data = "﻿" + buf.getvalue()  # BOM so Excel shows Bangla correctly
    return StreamingResponse(iter([data]), media_type="text/csv; charset=utf-8",
                             headers={"Content-Disposition": "attachment; filename=mad-ai-cases.csv"})
