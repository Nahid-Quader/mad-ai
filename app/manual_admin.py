"""Admin pages /admin/manuals: upload a manual, watch it being read, check it, use it (app/uploads.py)."""

import re
from urllib.parse import quote

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse, HTMLResponse, RedirectResponse

from . import admin_ui, db, documents, extraction, knowledge, manuals, modules, uploads
from .accounts import check_admin, log
from .admin_ui import e as _e
from .i18n import t

router = APIRouter()
HERE = "/admin/manuals"


def _go(path, done=""):
    return RedirectResponse(f"{HERE}{path}" + (f"?done={done}" if done else ""), status_code=303)


def _upload(uid):
    u = uploads.get(uid)
    if not u:
        raise HTTPException(404, t("ম্যানুয়ালটি পাওয়া যায়নি।", "This manual was not found."))
    return u


def _word_kind(module):
    return modules.local(modules.get(module), "name", module)


def _state(u):
    names = {"scan": (t("আপনার উত্তর লাগবে", "Needs your answer"), "warn"), "check": (t("যাচাই করুন", "Please check"), "warn"),
             "live": (t("ব্যবহার হচ্ছে", "In use"), "good"), "off": (t("বন্ধ", "Switched off"), ""),
             "failed": (t("থেমে গেছে", "Stopped"), "bad"), "stopped": (t("থেমে গেছে", "Stopped"), "bad")}
    return admin_ui.chip(*names.get(u["state"], (t("পড়া হচ্ছে…", "Reading…"), "info")))


def _name(u):
    return u["info"].get("name") or u["title"]


def _error(key, extra=None):
    return {
        "none": lambda: t("একটি ফাইল বাছুন।", "Choose a file."),
        "other": lambda: t("এই ধরনের ফাইল পড়া যায় না। PDF, Word (.docx) বা পৃষ্ঠার ছবি (JPG, PNG) দিন।",
                           "This kind of file cannot be read. Use a PDF, a Word file (.docx) or photos of the pages (JPG, PNG)."),
        "old_word": lambda: t("এই ধরনের Office ফাইল পড়া যায় না। ফাইলটি PDF হিসেবে save করে আবার দিন।",
                              "This kind of Office file cannot be read. Save it as a PDF and upload that."),
        "many": lambda: t("একবারে একটি ডকুমেন্ট দিন (বা এক ডকুমেন্টের কয়েকটি ছবি)।", "One document at a time (or several photos of one document)."),
        "photos": lambda: t(f"একবারে সর্বোচ্চ {uploads.MAX_PHOTOS}টি ছবি।", f"At most {uploads.MAX_PHOTOS} photos at a time."),
        "size": lambda: t("ফাইলটি ১০০ MB-এর চেয়ে বড়।", "The file is larger than 100 MB."),
        "same": lambda: t(f"এই ফাইলটি আগে থেকেই আছে: {extra}", f"MAD AI already has this file: {extra}"),
        "password": lambda: t("PDF-টি পাসওয়ার্ড দিয়ে বন্ধ। পাসওয়ার্ড ছাড়া save করে আবার দিন।",
                              "This PDF is locked with a password. Save it without the password and upload that."),
        "broken": lambda: t("ফাইলটি খোলা যায়নি। এটি নষ্ট হতে পারে।", "The file cannot be opened. It may be damaged."),
        "pages": lambda: t(f"ডকুমেন্টটি খুব বড় (সর্বোচ্চ {documents.MAX_PAGES} পৃষ্ঠা)। ভাগ করে দিন।",
                           f"The document is too long (at most {documents.MAX_PAGES} pages). Split it."),
        "photo": lambda: t("একটি ছবি পড়া যায়নি। JPG বা PNG দিন।", "One of the photos cannot be read. Use JPG or PNG."),
        "empty": lambda: t("ডকুমেন্টে পড়ার মতো কোনো লেখা নেই।", "There is no text in this document."),
    }.get(key, lambda: t("কিছু একটা ভুল হয়েছে। আবার চেষ্টা করুন।", "Something went wrong. Try again."))()


# ---------- The list and the upload ----------

@router.get(HERE, response_class=HTMLResponse)
def manual_list(done: str = "", me=Depends(check_admin)):
    cards = ""
    for u in uploads.list_all():
        n = len(uploads.faults(u)["codes"]) if u["copied"] else 0
        facts = [_word_kind(u["module"]), t(f"{u['pages']} পৃষ্ঠা", f"{u['pages']} pages") if u["pages"] else "",
                 t(f"{n}টি fault code", f"{n} fault codes") if n else "", f"{u['by']}, {u['at'][:10]}"]
        cards += (f'<a href="{HERE}/{u["id"]}">{admin_ui.icon("book")}<span><b>{_e(_name(u))}</b><small>{_e(" · ".join(filter(None, facts)))}</small>{_state(u)}</span>'
                  f'{admin_ui.icon("next")}</a>')
    built_in = [x for x in manuals.list_equipment() if x["manuals"] and not x["id"].startswith("up-")]
    rows = [[_e(x["name"]), _e(_word_kind(x["module"])), str(len(knowledge.fault_codes(x["id"])) or "-")] for x in built_in]
    body = (f'<div class="menu">{cards}</div>' if cards else admin_ui.empty(t(
        "এখনো কোনো ম্যানুয়াল আপলোড করা হয়নি।", "No manual has been uploaded yet.")))
    if rows:
        body += (f'<details class="card fold" style="margin-top:16px"><summary><b>{t("MAD AI-এর সঙ্গে আসা ম্যানুয়াল", "Manuals that came with MAD AI")} ({len(rows)})</b></summary>'
                 + admin_ui.table([t("ম্যানুয়াল", "Manual"), t("ধরন", "Type"), "Fault codes"], rows) + "</details>")
    return admin_ui.page(t("ম্যানুয়াল", "Manuals"), body, "manuals", intro=t(
        "PDF, Word ফাইল বা পৃষ্ঠার ছবি দিন। MAD AI পড়ে fault code ও সমাধান বের করে; আপনি যাচাই করার পর টেকনিশিয়ানরা ব্যবহার করতে পারেন।",
        "Upload a PDF, a Word file or photos of pages. MAD AI reads it and takes out the fault codes and solutions; technicians get it after you checked it."),
        action=f'<a class="btn go" href="{HERE}/add">{admin_ui.icon("plus")}{t("ম্যানুয়াল দিন", "Upload")}</a>',
        done=t("মুছে ফেলা হয়েছে", "Deleted") if done == "deleted" else "")


@router.get(HERE + "/add", response_class=HTMLResponse)
def upload_page(me=Depends(check_admin)):
    return _upload_page()


def _upload_page(error="", chosen=""):
    kinds = modules.all_modules()
    chosen = chosen or kinds[0]["id"]
    choice = "".join(f'<label><input type="radio" name="module" value="{_e(m["id"])}"{" checked" if m["id"] == chosen else ""}>'
                     f'<span>{_e(m.get("icon", ""))} {_e(modules.local(m, "name", m["id"]))}</span></label>' for m in kinds)
    return admin_ui.page(t("ম্যানুয়াল দিন", "Upload a manual"), (admin_ui.note(error, "bad") if error else "") + f"""
<form class="card" method="post" enctype="multipart/form-data" action="{HERE}/add">
<h3>{t('কিসের ডকুমেন্ট?', 'What is it for?')}</h3><div class="choice">{choice}</div>
<label>{t('ফাইল', 'File')} <small>{t('PDF, Word (.docx) বা এক ডকুমেন্টের ছবি (একসঙ্গে কয়েকটি)', 'PDF, Word (.docx), or photos of one document (several at once)')}</small>
<span class="file"><span class="btn">{t('ফাইল বাছুন', 'Choose a file')}</span><span class="chosen" data-many="{t('টি ফাইল', 'files')}">{t('কিছু বাছা হয়নি', 'Nothing chosen')}</span>
<input type="file" name="files" multiple required accept=".pdf,.docx,image/*"></span></label>
<button class="go" data-wait="{t('পাঠানো হচ্ছে… বড় ফাইলে কয়েক মিনিট লাগতে পারে', 'Uploading… a large file can take minutes')}">{t('পাঠান ও পড়া শুরু করুন', 'Upload and start reading')}</button></form>
<ul class="small tips"><li>{t('PDF সবচেয়ে ভালো: টেকনিশিয়ানরা পৃষ্ঠার ছবিও দেখতে পান। Word ফাইলের ভেতরের ছবি পড়া হয় না।', 'A PDF is best: technicians can also see its pages. Pictures inside a Word file are not read.')}</li>
<li>{t('কয়েকটি ছবি হলে ফাইলের নামের ক্রমে সাজানো হয়।', 'Several photos are put in the order of their file names.')}</li>
<li>{t('ইংরেজি ম্যানুয়াল সবচেয়ে ভালো কাজ করে।', 'Manuals in English work best.')}</li>
<li>{t('ফাইলটি এই কম্পিউটারে থাকে। পড়ার জন্য এর লেখা (আর স্ক্যান করা বা অস্পষ্ট পৃষ্ঠার ছবি) AI সেবায় পাঠানো হয়।', 'The file stays on this computer. Its text (and pictures of scanned or unclear pages) goes to the AI service to be read.')}</li></ul>""",
                         "manuals", back=HERE)


@router.post(HERE + "/add", response_class=HTMLResponse)
def upload_file(module: str = Form(""), files: list[UploadFile] = File(...), me=Depends(check_admin)):
    if module not in {m["id"] for m in modules.all_modules()}:
        return _upload_page(t("ধরন বাছুন।", "Choose the type."))
    try:
        uid = uploads.create([(f.filename, f.file) for f in files], module, me)
    except documents.DocumentError as x:
        if x.args[0] == "same":
            other, name = x.args[1]
            name = f'<a href="{HERE}/{_e(other)}">{_e(name)}</a>' if uploads.get(other) else _e(name)
            return _upload_page(_error("same", name), module)
        return _upload_page(_error(x.args[0]), module)
    log(me, "manual uploaded", uploads.get(uid)["title"])
    return _go(f"/{uid}")


# ---------- One manual ----------

@router.get(HERE + "/{uid}", response_class=HTMLResponse)
def manual_page(uid: str, done: str = "", me=Depends(check_admin)):
    said = {"used": t("ম্যানুয়াল এখন ব্যবহার হচ্ছে", "The manual is now in use"), "saved": t("সংরক্ষণ হয়েছে", "Saved"),
            "removed": t("সরানো হয়েছে", "Removed"), "off": t("বন্ধ করা হয়েছে", "Switched off")}.get(done, "")
    return _show(_upload(uid), done=said)


def _show(u, error="", done=""):
    working = u["state"] in uploads.WORKING
    head = f'<div class="card"><h3>{_e(_name(u))} {_state(u)}</h3><p class="meta">{_e(_word_kind(u["module"]))} · {_e(u["title"])}</p>'
    facts = [t(f"{u['pages']} পৃষ্ঠা", f"{u['pages']} pages") if u["pages"] else "",
             t(f"AI খরচ প্রায় {u['cents']:.1f} US cent", f"AI cost about {u['cents']:.1f} US cents") if u["cents"] >= 0.05 else "",
             f"{u['by']}, {u['at'][:10]}"]
    head += f'<p class="meta">{_e(" · ".join(filter(None, facts)))}</p>'
    remove = admin_ui.button(f"{HERE}/{u['id']}/delete", t("মুছে ফেলুন", "Delete"), "danger", t(
        "ম্যানুয়ালটি মুছে ফেলবেন? ফাইলটিও এই কম্পিউটার থেকে মুছে যাবে।", "Delete this manual? The file is removed from this computer too."))
    body = admin_ui.note(error, "bad") if error else ""
    if working:
        return admin_ui.page(_name(u), body + f'<div data-live>{head}{_steps(u)}</div><p class="small">{t("পাতাটি বন্ধ করতে পারেন, পড়া চলতে থাকবে। কম্পিউটার আর MAD AI চালু রাখুন।", "You can leave this page, reading goes on. Keep the computer and MAD AI running.")}</p>'
                             f'<div class="buttons">{remove}</div></div>', "manuals", back=HERE, done=done)
    if u["state"] in ("failed", "stopped"):
        why = (_error(u["error"][4:]) if u["error"].startswith("key:") else _e(u["error"])) or t(
            "MAD AI বন্ধ হওয়ায় পড়া থেমে গেছে।", "Reading stopped because MAD AI was closed.")
        final = u["error"] in ("key:password", "key:broken", "key:pages", "key:photo", "key:empty")
        again = "" if final else admin_ui.button(f"{HERE}/{u['id']}/again", t("আবার চেষ্টা করুন", "Try again"), "go")
        return admin_ui.page(_name(u), body + head + admin_ui.note(why, "bad") + f'<div class="buttons">{again}{remove}</div></div>', "manuals", back=HERE)
    if u["state"] == "scan":
        n = len(u["scanned"])
        cost, minutes = max(1, round(n * uploads.CENTS_PER_SCAN)), max(1, round(n / 25))
        ask = t(f"{u['pages']} পৃষ্ঠার মধ্যে {n}টি শুধু ছবি (স্ক্যান), তাতে পড়ার মতো লেখা নেই। AI ছবি থেকে পড়তে পারে: খরচ প্রায় {cost} US cent, সময় প্রায় {minutes} মিনিট।",
                f"{n} of {u['pages']} pages are only pictures (scanned), without text. The AI can read them from the pictures: about {cost} US cents and {minutes} minutes.")
        skip = "" if n >= u["pages"] else admin_ui.button(f"{HERE}/{u['id']}/scan", t("ছবিগুলো বাদ দিন", "Leave them out"), read="skip")
        return admin_ui.page(_name(u), body + head + admin_ui.note(ask, "warn") + '<div class="buttons">' + admin_ui.button(
            f"{HERE}/{u['id']}/scan", t("AI দিয়ে পড়ুন", "Read them with AI"), "go", read="read") + skip + remove + "</div></div>", "manuals", back=HERE)

    data = uploads.faults(u)
    codes, unclear = data["codes"], data["unclear"]
    if codes or unclear:
        head += (f'<p><b>{t(f"{len(codes)}টি fault code তৈরি", f"{len(codes)} fault codes ready")}</b>'
                 + (f', <b class="warntext">{t(f"{len(unclear)}টি অস্পষ্ট", f"{len(unclear)} unclear")}</b>' if unclear else "") + "</p>")
    else:
        head += f'<p>{t("কোনো fault code তালিকা পাওয়া যায়নি। AI তবু এর পৃষ্ঠাগুলো খুঁজে পড়তে পারবে।", "No list of fault codes was found. The AI can still search and read its pages.")}</p>'
    if u.get("gaps") and u["state"] == "check":
        head += admin_ui.note(t(f"এই পৃষ্ঠাগুলোর সব লেখা কপি হয়নি, ম্যানুয়ালের সঙ্গে মিলিয়ে দেখুন: {', '.join(map(str, u['gaps']))}",
                                f"Not all text of these pages was copied, please compare them with the manual: {', '.join(map(str, u['gaps']))}"), "warn")
    if u["info"].get("unsure") and u["state"] == "check":
        head += admin_ui.note(f'{t("AI নিশ্চিত নয়", "The AI is not sure")}: {_e(u["info"]["unsure"])}', "warn")
    if u["foreign"]:
        head += admin_ui.note(t("ডকুমেন্টটি ইংরেজিতে নয়: MAD AI নিজে নিজে কপি মিলিয়ে দেখতে পারে না, আর খোঁজাও কম কাজ করে। ইংরেজিটি থাকলে সেটি দিন।",
                                "This document is not in English: MAD AI cannot check the copy by itself, and searching works less well. Use the English one if there is one."), "warn")
    if u["state"] == "live":
        head += f'<div class="buttons">{admin_ui.button(f"{HERE}/{u["id"]}/off", t("বন্ধ করুন", "Switch off"), "danger", t("এই ম্যানুয়াল আর ব্যবহার হবে না। পরে আবার চালু করতে পারবেন।", "This manual will not be used any more. You can switch it on again later."))}{remove}</div>'
    body += head + "</div>" + _unclear(u, unclear) + _use_form(u, len(unclear)) + _codes(u, codes) + _pages_form(u)
    if u["state"] != "live":
        body += f'<div class="buttons">{remove}</div>'
    return admin_ui.page(_name(u), body, "manuals", back=HERE, done=done)


def _steps(u):
    steps = [(("queued", "reading", "scanning"), t("পৃষ্ঠাগুলো পড়া", "Reading the pages")),
             (("finding",), t("কোন যন্ত্রের, আর fault code কোথায়", "Which machine it is, and where the fault codes are")),
             (("copying",), t("Fault code, কারণ ও সমাধান কপি করা", "Copying the fault codes, causes and solutions")),
             (("naming",), t("নাম ও পার্ট অনুযায়ী সাজানো", "Sorting by fault name and part")),
             ((), t("আপনার যাচাই", "Your check"))]
    at = next(i for i, (states, _) in enumerate(steps) if u["state"] in states)
    done, total = uploads.progress(u["id"])
    bar = f'<progress max="{total}" value="{done}"></progress> <small>{done} / {total}</small>' if total else "<progress></progress>"
    if u["state"] == "queued":
        bar = f'<small>{t("অপেক্ষায় আছে…", "Waiting for its turn…")}</small>'
    return '<ol class="steps work">' + "".join(
        f'<li class="{"done" if i < at else "now" if i == at else ""}"><h3>{name}</h3>{bar if i == at else ""}</li>' for i, (_, name) in enumerate(steps)) + "</ol>"


def _warning(text):
    if text.startswith("words not in the manual: "):
        return t("পৃষ্ঠায় এই শব্দগুলো নেই: ", "These words are not on the page: ") + _e(text.split(": ", 1)[1])
    if text.startswith("no solution"):
        return t("একটি কারণের সমাধান নেই।", "A cause has no solution.")
    return {"code not found on the pages": t("পৃষ্ঠায় এই code পাওয়া যায়নি।", "This code was not found on the page."),
            "no cause given": t("কোনো কারণ লেখা নেই।", "No cause is given."),
            "not readable in the scan": t("স্ক্যানের কিছু অংশ পড়া যায়নি ([?])।", "Part of the scan could not be read ([?]).")}.get(text, _e(text))


def _code_address(u, code):
    return f'{HERE}/{u["id"]}/code?code={quote(code, safe="")}'


def _unclear(u, unclear):
    if not unclear:
        return ""
    cards = "".join(f'<div class="card new"><h3>{_e(c["code"])} · {_e(c["description"])}</h3><p class="meta">{t("পৃষ্ঠা", "Page")} {c["page"]}</p>'
                    + "".join(f"<p>{_warning(w)}</p>" for w in dict.fromkeys(c["warnings"]))
                    + f'<div class="buttons"><a class="btn go" href="{_code_address(u, c["code"])}">{t("পৃষ্ঠা দেখে ঠিক করুন", "Check with the page")}</a>'
                    + admin_ui.button(f"{HERE}/{u['id']}/code/remove", t("বাদ দিন", "Leave out"), "danger", t(f"{c['code']} বাদ দেবেন?", f"Leave {c['code']} out?"), code=c["code"])
                    + "</div></div>" for c in unclear)
    return (f'<h2>{t("অস্পষ্ট", "Unclear")} ({len(unclear)})</h2>'
            + admin_ui.note(t("এগুলো ঠিকমতো কপি হয়েছে কিনা নিশ্চিত নয়। ঠিক না করা পর্যন্ত কেউ এগুলো পাবে না।",
                              "It is not certain that these were copied correctly. Nobody gets them until you have checked them."), "warn") + cards)


def _use_form(u, unclear):
    info, units = u["info"], modules.units(u["module"])
    field = lambda label, name, needed="": f'<label>{label}<input name="{name}" value="{_e(info.get(name, ""))}" maxlength="150" {needed}></label>'
    general = ("general", t("সাধারণ ডকুমেন্ট: AI শুধু ধারণা নেয়", "A general document: the AI takes only ideas from it"))
    if units:
        roles = [("part", t(f"এই পার্ট বা মডেলের {_word_kind(u['module'])}", f"{_word_kind(u['module'])}s with this part or model")), general]
    else:
        roles = [("new", t("নতুন controller / যন্ত্র: টেকনিশিয়ানরা তালিকায় পাবেন", "A new controller or machine: technicians find it in the list"))]
        roles += [(f"with:{x['id']}", t(f"{x['name']}-এর বাড়তি ডকুমেন্ট", f"An extra document for {x['name']}")) for x in manuals.list_equipment()
                  if x["module"] == u["module"] and x["id"] != u["id"] and not (x["goes_with"] or x["document"] or x["general"] or x["component"])]
        if info["role"].startswith("with:") and info["role"] not in dict(roles):
            roles.append((info["role"], t("যে যন্ত্রটি এখন তালিকায় নেই", "A machine that is not in the list now")))
        roles.append(general)
    options = "".join(f'<option value="{_e(v)}"{" selected" if v == info["role"] else ""}>{_e(name)}</option>' for v, name in roles)
    form = f"""<form class="card" method="post" action="{HERE}/{u['id']}/use"{f''' data-ask="{_e(t(f'{unclear}টি অস্পষ্ট code বাদ থাকবে, পরে ঠিক করতে পারবেন। এখন ব্যবহার করবেন?', f'{unclear} unclear codes are left out; you can check them later. Use the manual now?'))}"''' if unclear and u['state'] != 'live' else ''}>
<h3>{t('তথ্য ঠিক আছে?', 'Is this right?')}</h3>
{field(t('নাম', 'Name'), 'name', 'required')}<div class="two">{field(t('ব্র্যান্ড', 'Brand'), 'brand')}{field(t('মডেল', 'Model'), 'model')}</div>
<label>{t('কোথায় ব্যবহার হবে', 'Used for')}<select name="role">{options}</select></label>"""
    if units:
        labels = uploads.match_fields(u["module"])
        grouped = {}
        for m in info.get("match", []):
            grouped.setdefault(m["field"], []).append(m["text"])
        rows = "".join('<div class="two"><select name="field" aria-label="' + t("তথ্যের নাম", "Field") + '">' + "".join(
            f'<option value="{_e(k)}"{" selected" if k == key else ""}>{_e(v)}</option>' for k, v in labels.items())
            + f'</select><input name="text" value="{_e(", ".join(texts))}" placeholder="{t("যেমন", "for example")}: 7320, 7310" aria-label="{t("মডেল", "Model")}"></div>'
            for key, texts in [*grouped.items(), ("controller_model" if "controller_model" in labels else "", [])])
        fits = [x["unit_id"] for x in db.list_units(u["module"]) if manuals.fits([{m["field"]: m["text"]} for m in info.get("match", [])], x["record"])]
        form += (f'<div class="match"><b>{t("যে রেকর্ডে এই মডেল আছে", "Machines with this in their record")}</b> <small class="meta">{t("কয়েকটি হলে comma দিন", "several: put commas between them")}</small>{rows}'
                 + f'<p class="small">{t("এখন মিলছে", "Fits now")}: {_e(", ".join(fits[:12])) or t("কোনোটি নয়। রেকর্ডে এই মডেল লেখা হলে নিজে থেকেই মিলবে।", "none. It fits by itself once a record has this model.")}</p></div>')
    button = t("পরিবর্তন সংরক্ষণ করুন", "Save changes") if u["state"] == "live" else "✓ " + t("এই ম্যানুয়াল ব্যবহার করুন", "Use this manual")
    return form + f'<button class="go">{button}</button></form>'


def _codes(u, codes):
    add = f'<a class="btn" href="{HERE}/{u["id"]}/code">{admin_ui.icon("plus")}{t("Code যোগ করুন", "Add a code")}</a>'
    missing = admin_ui.note(t("এগুলো পৃষ্ঠায় আছে কিন্তু তালিকায় নেই (বেশির ভাগ সময় \"Reserved\")", "These are on the pages but not in the list (most often \"Reserved\")")
                            + f': <b>{_e(", ".join(u["missing"][:60]))}</b>') if u["missing"] else ""
    if not codes:
        return missing + f'<div class="buttons">{add}</div>'
    rows = "".join(f'<a href="{_code_address(u, c["code"])}"><span><b>{_e(c["code"])}</b>{"" if c["description"].lower() in ("", c["code"].lower()) else " · " + _e(c["description"])}'
                   f'<small>{t(f"পৃষ্ঠা {c['page']} · {len(c['causes'])}টি কারণ", f"page {c['page']} · {len(c['causes'])} cause{'' if len(c['causes']) == 1 else 's'}")}</small></span>{admin_ui.icon("next")}</a>' for c in codes)
    return (f'<details class="card fold"><summary><b>Fault code ({len(codes)})</b></summary>{missing}'
            + f'<p class="small">{t("একটিতে চাপলে পৃষ্ঠার ছবির পাশে মিলিয়ে দেখতে ও ঠিক করতে পারবেন।", "Tap one to compare it with the page and correct it.")}</p><div class="menu">{rows}</div>'
            + f'<div class="buttons">{add}</div></details>')


def _pages_form(u):
    tables = u["info"].get("tables", [])
    now = ", ".join(f"{x['first']}-{x['last']}" if x["first"] != x["last"] else str(x["first"]) for x in tables)
    named = bool(tables) and not any(x["codes"] for x in tables)
    return f"""<details class="card fold"><summary><b>{t('ভুল পৃষ্ঠা থেকে পড়া হয়েছে?', 'Read from the wrong pages?')}</b></summary>
<form method="post" action="{HERE}/{u['id']}/pages" data-ask="{_e(t('এখনকার fault code তালিকা ও আপনার সংশোধন বদলে যাবে। আবার পড়বেন?', 'The list of fault codes and your corrections are replaced. Read again?'))}">
<label>{t('Fault code তালিকার পৃষ্ঠা', 'Pages with the fault code list')} <small>{t(f'PDF-এর পৃষ্ঠা নম্বর, ১ থেকে {u["pages"]}', f'page numbers of the PDF, 1 to {u["pages"]}')}</small>
<input name="pages" value="{_e(now)}" placeholder="184-203, 210" required></label>
<label>{t('তালিকায় আছে', 'The list has')}<select name="named"><option value="0">{t('Code নম্বর (E01, 23, …)', 'Code numbers (E01, 23, …)')}</option><option value="1"{' selected' if named else ''}>{t('শুধু নাম বা সমস্যা (Low oil pressure, …)', 'Only names or symptoms (Low oil pressure, …)')}</option></select></label>
<button>{t('আবার পড়ুন', 'Read again')}</button></form></details>"""


@router.post(HERE + "/{uid}/again")
def try_again(uid: str, me=Depends(check_admin)):
    if _upload(uid)["state"] in ("failed", "stopped"):
        uploads.start(uid)
    return _go(f"/{uid}")


@router.post(HERE + "/{uid}/scan")
def scan_answer(uid: str, read: str = Form(...), me=Depends(check_admin)):
    if _upload(uid)["state"] == "scan":
        uploads.start(uid, scan="read" if read == "read" else "skip")
    return _go(f"/{uid}")


READY = ("check", "live", "off")


def _ready(uid):
    u = _upload(uid)
    if u["state"] not in READY:
        raise HTTPException(409, t("ম্যানুয়ালটি এখনো পড়া হচ্ছে।", "This manual is still being read."))
    return u


@router.post(HERE + "/{uid}/pages", response_class=HTMLResponse)
def other_pages(uid: str, pages: str = Form(...), named: str = Form("0"), me=Depends(check_admin)):
    u = _ready(uid)
    ranges = [(int(a), int(b or a)) for a, b in re.findall(r"(\d+)(?:\s*[-–—]\s*(\d+))?", pages)]
    tables = extraction.clean_tables([{"first": a, "last": b, "codes": named != "1"} for a, b in ranges], u["pages"])
    if not tables or any(not 1 <= a <= b <= u["pages"] for a, b in ranges):
        return _show(u, t(f"সঠিক পৃষ্ঠা নম্বর লিখুন (১ থেকে {u['pages']})।", f"Enter page numbers between 1 and {u['pages']}."))
    uploads.read_again(uid, tables)
    log(me, "manual read again", _name(u), pages)
    return _go(f"/{uid}")


@router.post(HERE + "/{uid}/use", response_class=HTMLResponse)
def use_manual(uid: str, name: str = Form(...), brand: str = Form(""), model: str = Form(""), role: str = Form(...),
               field: list[str] = Form([]), text: list[str] = Form([]), me=Depends(check_admin)):
    u = _ready(uid)
    clean = lambda v: " ".join(v.split())[:150]
    allowed = uploads.match_fields(u["module"])
    match = [{"field": f, "text": part} for f, x in zip(field, text) if f in allowed for part in map(clean, x.split(",")) if manuals._norm(part)]
    units = bool(modules.units(u["module"]))
    info = {"name": clean(name), "brand": clean(brand), "model": clean(model), "role": role, "match": match if units else []}
    shown = dict(u, info={**u["info"], **info})
    if not info["name"]:
        return _show(shown, t("নাম লিখুন।", "Enter a name."))
    if role == "part" and units and not match:
        return _show(shown, t("কোন মডেলের জন্য তা লিখুন, অথবা \"সাধারণ ডকুমেন্ট\" বাছুন।", "Enter the model it is for, or choose \"A general document\"."))
    if role not in ("general", "part" if units else "new") and not (not units and role.startswith("with:") and manuals.get_equipment(role[5:])):
        return _show(shown, t("কোথায় ব্যবহার হবে তা বাছুন।", "Choose what it is used for."))
    if any(x["name"].lower() == info["name"].lower() and x["id"] != uid for x in manuals.list_equipment()):
        return _show(shown, t("এই নামে আরেকটি ম্যানুয়াল আছে। আলাদা নাম দিন।", "Another manual has this name. Give it a different one."))
    uploads.use(uid, info, me)
    log(me, "manual changed" if u["state"] == "live" else "manual in use", info["name"])
    return _go(f"/{uid}", "saved" if u["state"] == "live" else "used")


@router.post(HERE + "/{uid}/off")
def manual_off(uid: str, me=Depends(check_admin)):
    u = _upload(uid)
    uploads.switch_off(uid)
    log(me, "manual switched off", _name(u))
    return _go(f"/{uid}", "off")


@router.post(HERE + "/{uid}/delete")
def manual_delete(uid: str, me=Depends(check_admin)):
    u = _upload(uid)
    uploads.delete(uid)
    log(me, "manual deleted", _name(u))
    return _go("", "deleted")


# ---------- One fault code ----------

@router.get(HERE + "/{uid}/page/{page}.jpg")
def page_picture(uid: str, page: int, me=Depends(check_admin)):
    picture = uploads.page_picture(_upload(uid), page)
    if not picture:
        raise HTTPException(404, "page picture not available")
    return FileResponse(picture, media_type="image/jpeg", headers={"Cache-Control": "private, max-age=86400"})


@router.get(HERE + "/{uid}/code", response_class=HTMLResponse)
def code_page(uid: str, code: str = "", me=Depends(check_admin)):
    u = _ready(uid)
    entry, _ = uploads.find_code(u, code) if code else (None, False)
    if code and not entry:
        return _go(f"/{uid}")
    return _code_page(u, entry or {"code": "", "description": "", "level": "", "page": "", "causes": [], "warnings": []}, code)


def _code_page(u, c, old, error=""):
    cause = lambda n, i: f"""<fieldset><input type="hidden" name="subcode" value="{_e(i['subcode'])}">
{f'<p class="meta">Subcode {_e(i["subcode"])}</p>' if i['subcode'] else ''}<label>{t('কারণ', 'Cause')} {n}<textarea name="cause" rows="2">{_e(i['cause'])}</textarea></label>
<label>{t('সমাধান', 'Solution')}<textarea name="solution" rows="3">{_e(i['solution'])}</textarea></label></fieldset>"""
    empty = {"subcode": "", "cause": "", "solution": ""}
    causes = "".join(cause(n, i) for n, i in enumerate([*c["causes"], empty], 1))
    page = c["page"] if isinstance(c["page"], int) else 0
    pictures = "".join(f'<figure><figcaption>{t("পৃষ্ঠা", "Page")} {n}</figcaption><a data-window href="{HERE}/{u["id"]}/page/{n}.jpg"><img loading="lazy" src="{HERE}/{u["id"]}/page/{n}.jpg" alt="{t("পৃষ্ঠা", "Page")} {n}"></a></figure>'
                       for n in (page, page + 1) if page and uploads.page_picture(u, n))
    if not pictures and page:
        texts = documents.load_text(uploads.document(u))
        pictures = f"<pre class='small'>{_e(texts[page - 1])}</pre>" if page <= len(texts) else ""
    body = (admin_ui.note(error, "bad") if error else "") + "".join(admin_ui.note(_warning(w), "warn") for w in dict.fromkeys(c.get("warnings", []))) + f"""
<div class="{'beside' if pictures else ''}"><form class="card" method="post" action="{HERE}/{u['id']}/code"><input type="hidden" name="old" value="{_e(old)}">
<div class="two"><label>Code<input name="code" required maxlength="80" value="{_e(c['code'])}" autocapitalize="none" autocomplete="off"></label>
<label>{t('পৃষ্ঠা', 'Page')}<input name="page" required inputmode="numeric" value="{_e(c['page'])}" autocomplete="off"></label></div>
<label>{t('বর্ণনা', 'Description')}<input name="description" maxlength="300" value="{_e(c['description'])}"></label>
<label>Level <small>{t('(থাকলে)', '(if printed)')}</small><input name="level" maxlength="60" value="{_e(c['level'])}"></label>
<p class="small">{t('ম্যানুয়ালের লেখাই হুবহু লিখুন, ইংরেজিতে। খালি কারণ সংরক্ষণ হয় না।', 'Use the exact words of the manual, in English. An empty cause is not saved.')}</p>{causes}
<button class="go">✓ {t('ঠিক আছে, সংরক্ষণ করুন', 'This is right, save')}</button></form>{f'<div class="paper">{pictures}</div>' if pictures else ''}</div>"""
    if old:
        body += f'<div class="buttons">{admin_ui.button(f"{HERE}/{u["id"]}/code/remove", t("এই code বাদ দিন", "Leave this code out"), "danger", t(f"{old} বাদ দেবেন?", f"Leave {old} out?"), code=old)}</div>'
    return admin_ui.page(c["code"] or t("Code যোগ করুন", "Add a code"), body, "manuals", back=f"{HERE}/{u['id']}")


@router.post(HERE + "/{uid}/code", response_class=HTMLResponse)
def code_save(uid: str, code: str = Form(...), old: str = Form(""), description: str = Form(""), level: str = Form(""), page: str = Form(""),
              subcode: list[str] = Form([]), cause: list[str] = Form([]), solution: list[str] = Form([]), me=Depends(check_admin)):
    u = _ready(uid)
    clean = lambda v: " ".join(v.split())
    causes = [{"subcode": clean(s), "cause": clean(c)[:2000], "solution": clean(x)[:4000]} for s, c, x in zip(subcode, cause, solution) if c.strip() or x.strip()]
    entry = {"code": clean(code)[:80], "description": clean(description)[:300] or clean(code)[:80], "level": clean(level)[:60],
             "page": int(page) if page.strip().isdecimal() else page, "causes": causes}
    if not entry["code"]:
        return _code_page(u, entry, old, t("Code লিখুন।", "Enter the code."))
    if not isinstance(entry["page"], int) or not 1 <= entry["page"] <= u["pages"]:
        return _code_page(u, entry, old, t(f"পৃষ্ঠা ১ থেকে {u['pages']}-এর মধ্যে।", f"The page is between 1 and {u['pages']}."))
    if not uploads.save_code(u, old, entry):
        return _code_page(u, entry, old, t("এই code তালিকায় আগে থেকেই আছে।", "This code is already in the list."))
    log(me, "fault code checked", f"{_name(u)}: {entry['code']}")
    return _go(f"/{uid}", "saved")


@router.post(HERE + "/{uid}/code/remove")
def code_remove(uid: str, code: str = Form(...), me=Depends(check_admin)):
    u = _ready(uid)
    uploads.remove_code(u, code)
    log(me, "fault code left out", f"{_name(u)}: {code}")
    return _go(f"/{uid}", "removed")
