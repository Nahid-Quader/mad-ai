"""Manuals an admin uploads (pages: app/manual_admin.py): from the file to knowledge the app uses.

Each upload is a folder DATA_DIR/manuals/<id>/ of the same kind as the ones in manuals/: the original
file, its text, page pictures, fault codes (.faults.json) and knowledge rows (.knowledge.json), plus
upload.json with its state:

    queued -> reading -> (scan: asks first) -> finding -> copying -> naming -> check -> live <-> off
    failed / stopped: "Try again" goes on where it was

Nothing is used by technicians or the AI before an admin pressed "Use this manual": only then the
folder gets its equipment.json (app/manuals.py). Codes that were not copied cleanly wait in the
"unclear" list of .faults.json, which nothing reads, until the admin corrected or removed them.
"""

import concurrent.futures
import contextvars
import hashlib
import json
import os
import queue
import re
import secrets
import shutil
import threading
from datetime import datetime, timezone
from pathlib import Path

from . import ai, config, db, documents, extraction, knowledge, manuals, modules

MAX_BYTES = 100 * 1024 * 1024
MAX_PHOTOS = 40
FREE_SCAN = 20         # so many scanned pages are read without asking (about 2 US cents)
CENTS_PER_SCAN = 0.1   # about, for the question before a long scan
WORKING = ("queued", "reading", "scanning", "finding", "copying", "naming")

_lock = threading.RLock()
_queue = queue.Queue()
_worker = None
_progress = {}   # id -> (done, total) of the running step
_gone = set()    # deleted while being read: the worker stops


class _Stop(Exception):
    pass


def _now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


# ---------- The files of an upload ----------

def _write(path, data):
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    try:
        os.replace(tmp, path)
    except PermissionError:  # Windows: somebody is just reading it
        path.write_text(tmp.read_text(encoding="utf-8"), encoding="utf-8")
        tmp.unlink(missing_ok=True)


def folder(uid):
    path = manuals.uploads_dir() / uid if re.fullmatch(r"up-[a-z0-9-]+", uid or "") else None
    return path if path and (path / "upload.json").exists() else None


def get(uid):
    """The upload's data (upload.json), or None."""
    with _lock:
        path = folder(uid)
        return json.loads((path / "upload.json").read_text(encoding="utf-8")) if path else None


def list_all():
    root = manuals.uploads_dir()
    found = [get(p.name) for p in root.iterdir()] if root.exists() else []
    return sorted(filter(None, found), key=lambda u: u["at"], reverse=True)


def update(uid, **values):
    with _lock:
        u = get(uid)
        if u is None or uid in _gone:
            raise _Stop
        u.update(values)
        _write(folder(uid) / "upload.json", u)
        return u


def document(u):
    return manuals.uploads_dir() / u["id"] / u["file"]


def _side(u, ending):
    return document(u).with_suffix(ending)


def faults(u):
    """{"codes": [...], "unclear": [...], ...} of .faults.json."""
    path = _side(u, ".faults.json")
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else {
        "manual": u["file"], "equipment_id": u["id"], "pages": [0, 0], "model": "", "made_at": "", "checked": "",
        "codes": [], "unclear": []}


def progress(uid):
    return _progress.get(uid, (0, 0))


def page_picture(u, page):
    path = _side(u, ".pages") / f"p{page:04d}.jpg"
    return path if path.exists() else None


# ---------- Taking a file in ----------

def _kind(head, name):
    if b"%PDF-" in head[:1024]:
        return "pdf"
    if head.startswith((b"\xff\xd8", b"\x89PNG")) or (head[:4] == b"RIFF" and head[8:12] == b"WEBP"):
        return "photo"
    if head.startswith(b"PK") and name.lower().endswith((".docx", ".docm")):
        return "word"
    return "old_word" if head.startswith(b"\xd0\xcf\x11\xe0") or head.startswith(b"PK") else "other"


def _hash(path):
    with open(path, "rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def _same_file(path, sha):
    """An equipment or upload that already has exactly this file: (id, name), or None."""
    for u in list_all():
        if sha == u["sha"]:
            return u["id"], u["info"].get("name") or u["title"]
    size = path.stat().st_size
    for eq in manuals.list_equipment():
        for p in manuals.folder(eq["id"]).glob("*.pdf"):
            if p.stat().st_size == size and _hash(p) == sha:
                return eq["id"], eq["name"]
    return None


def create(files, module, user):
    """files: [(name, open file)], one PDF or Word file or photos of pages. Returns the new upload's id.
    Raises documents.DocumentError(key[, (id, name) of the same file])."""
    files = [(Path(name or "").name, f) for name, f in files if name]
    if not files:
        raise documents.DocumentError("none")
    kinds = []
    for name, f in files:
        kinds.append(_kind(f.read(1024), name))
        f.seek(0)
    if bad := next((k for k in kinds if k in ("other", "old_word")), None):
        raise documents.DocumentError(bad)
    if len(files) > 1 and set(kinds) != {"photo"}:
        raise documents.DocumentError("many")
    if len(files) > MAX_PHOTOS:
        raise documents.DocumentError("photos")
    files.sort(key=lambda x: [int(p) if p.isdigit() else p.lower() for p in re.split(r"(\d+)", x[0])])

    title = files[0][0]
    stem = re.sub(r"[^A-Za-z0-9._()-]+", "-", Path(title).stem).strip("-. ")[:70] or "manual"
    uid = "up-" + (re.sub(r"[^a-z0-9]+", "-", stem.lower()).strip("-")[:40] or "manual").strip("-") + "-" + secrets.token_hex(2)
    ending = ".docx" if kinds[0] == "word" else ".pdf"
    taken = {m["file"].lower() for e in manuals.list_equipment() for m in manuals._manuals(e["id"])} | {
        u["file"].lower() for u in list_all()}
    if (stem + ending).lower() in taken:  # the name tells the manuals apart in every answer
        stem += "-" + uid[-4:]
    home = manuals.uploads_dir() / uid
    home.mkdir(parents=True)
    path = home / (stem + ending)
    try:
        if kinds[0] == "photo":
            data = [f.read(MAX_BYTES + 1) for _, f in files]
            if sum(map(len, data)) > MAX_BYTES:
                raise documents.DocumentError("size")
            documents.photos_to_pdf(data, path)
            sha = hashlib.sha256(b"".join(data)).hexdigest()
        else:
            left = MAX_BYTES
            with open(path, "wb") as out:
                while part := files[0][1].read(1 << 20):
                    left -= len(part)
                    if left < 0:
                        raise documents.DocumentError("size")
                    out.write(part)
            sha = _hash(path)
        if same := _same_file(path, sha):
            raise documents.DocumentError("same", same)
        _write(home / "upload.json", {
            "id": uid, "module": module, "file": path.name, "title": title, "photos": len(files) if kinds[0] == "photo" else 0,
            "sha": sha, "at": _now(), "by": user["name"], "state": "queued", "error": "", "cents": 0.0,
            "pages": 0, "scanned": [], "scan": "", "foreign": False, "info": {}, "copied": False, "missing": [], "gaps": []})
    except BaseException:
        shutil.rmtree(home, ignore_errors=True)
        raise
    start(uid)
    return uid


# ---------- Reading it (one document at a time, in the background) ----------

def start(uid, **values):
    """Put it in the queue: a new upload, "Try again", or a changed answer or page list (values)."""
    global _worker
    with _lock:
        update(uid, state="queued", error="", **values)
        _queue.put((uid, contextvars.copy_context()))
        if not _worker or not _worker.is_alive():
            _worker = threading.Thread(target=_work, daemon=True, name="manuals")
            _worker.start()


def recover():
    """At start-up: what was being read when the app was closed waits for "Try again"."""
    for path in manuals.uploads_dir().glob("up-*"):
        if not (path / "upload.json").exists():  # deleted while Windows still had a file open
            shutil.rmtree(path, ignore_errors=True)
    for u in list_all():
        if u["state"] in WORKING:
            update(u["id"], state="stopped")


def _work():
    while True:
        uid, context = _queue.get()
        try:
            context.run(_read, uid)
        except _Stop:
            pass
        except (documents.DocumentError, ai.AIError, Exception) as e:  # noqa: BLE001: the next one must still run
            print(f"manual upload {uid}: {type(e).__name__}: {e}")
            message = ("key:" + e.args[0] if isinstance(e, documents.DocumentError) else str(e) if isinstance(e, ai.AIError)
                       else "key:unknown")
            try:
                update(uid, state="failed", error=message)
            except _Stop:
                pass
        finally:
            _progress.pop(uid, None)


def _read(uid):
    """Every step that is not done yet."""
    def show(done, total):
        if uid in _gone:
            raise _Stop
        _progress[uid] = (done, total)

    def step(state, **values):
        _progress.pop(uid, None)
        return update(uid, state=state, **values)
    u = get(uid)
    if not u:
        return
    path, meter = document(u), extraction.Meter(u["cents"])
    try:
        if not u["pages"]:
            step("reading")
            result = documents.read_word(path) if path.suffix == ".docx" else documents.read_pdf(path, show)
            letters = [c for page in documents.load_text(path) for c in page if c.isalpha()]
            u = update(uid, pages=result["pages"], scanned=result["scanned"],
                       foreign=bool(letters) and sum(c.isascii() for c in letters) < 0.6 * len(letters))
        if u["scanned"] and u["scan"] != "skip":
            if len(u["scanned"]) > FREE_SCAN and u["scan"] != "read":
                step("scan")
                return
            step("scanning")
            _read_scans(u, meter, show)
            u = get(uid)
        pages = documents.load_text(path)
        if not any(p.strip() for p in pages):
            raise documents.DocumentError("empty")
        if not u["info"]:
            step("finding")
            units = modules.units(u["module"])
            info = extraction.recognise(pages, documents.contents(pages), u["module"],
                                        match_fields(u["module"]) if units else None, meter)
            info["role"] = _suggest_role(u["module"], info)
            u = update(uid, info=info, cents=meter.cents)
        if not u["copied"]:
            step("copying")
            tables, module = u["info"]["tables"], u["module"]
            near = {n for x in tables for n in range(x["first"] - 1, x["last"] + 2)}
            gaps = []
            codes = extraction.fault_codes(pages, tables, module, reread=config.CHECK_MODEL, meter=meter, progress=show,
                                           pictures=_side(u, ".pages"), borders=documents.with_borders(path, near), gaps=gaps)
            step("naming", cents=meter.cents)
            extraction.name_faults(codes, uid, module, meter=meter)
            extraction.sort_causes(codes, module, meter=meter)
            data = {"manual": u["file"], "equipment_id": uid, "tables": tables,
                    "pages": [tables[0]["first"], tables[-1]["last"]] if tables else [0, 0],
                    "model": config.SUMMARY_MODEL, "made_at": _now()[:10], "checked": "",
                    "codes": [c for c in codes if not c["warnings"]], "unclear": [c for c in codes if c["warnings"]]}
            _, parts = extraction.knowledge_rows(codes)
            aliases = extraction.same_names(parts, pages, tables, module, meter=meter)
            _save_codes(u, data, aliases)
            update(uid, copied=True, gaps=gaps, missing=extraction.not_copied(pages, tables, codes))
        step("check")
    finally:
        if uid not in _gone and get(uid):
            update(uid, cents=round(meter.cents, 3))


def _read_scans(u, meter, show):
    path, left = document(u), list(u["scanned"])
    total, here = len(left), contextvars.copy_context()
    show(0, total)
    with concurrent.futures.ThreadPoolExecutor(max_workers=5) as pool:
        while left:  # saved after every few pages, so "Try again" does not pay twice
            now, left = left[:10], left[10:]
            texts = list(pool.map(lambda n: here.copy().run(extraction.read_picture, page_picture(u, n), meter), now))
            pages = documents.load_text(path)
            for n, text in zip(now, texts):
                if text:
                    pages[n - 1] = "[scanned page]\n" + text
            documents.save_text(path, pages)
            update(u["id"], scanned=left, cents=meter.cents)
            show(total - len(left), total)


def match_fields(module):
    """{record field: label} that can tell that a machine has a certain product. Not the brand: one
    engine's manual would then be used for every engine of that maker."""
    return {k: v for k, v in modules.field_labels(module).items() if k.endswith(("_model", "_part_number"))}


def _suggest_role(module, info):
    """What the document is for, as a first guess for the admin: "new", "with:<equipment>", "part" or "general"."""
    if modules.units(module):  # numbered machines (generators): used when the machine's record fits
        return "part" if info["match"] else "general"
    if info["kind"] != "machine":
        return "general"
    model = manuals._norm(info["model"])
    for e in manuals.list_equipment() if len(model) >= 4 else []:
        if e["module"] == module and not (e["goes_with"] or e["document"] or e["general"]):
            theirs = manuals._norm(e["model"])
            if model in manuals._norm(e["name"] + e["model"]) or (len(theirs) >= 4 and theirs in model):
                return "with:" + e["id"]
    return "new"


# ---------- Fault codes: the admin's corrections ----------

def _save_codes(u, data, aliases=None):
    """Write .faults.json and the knowledge rows made from it; a manual in use changes at once."""
    _write(_side(u, ".faults.json"), data)
    path = _side(u, ".knowledge.json")
    if aliases is None:
        aliases = json.loads(path.read_text(encoding="utf-8")).get("aliases", []) if path.exists() else []
    rows, parts = extraction.knowledge_rows(data["codes"])
    _write(path, {"manual": u["file"], "equipment_id": u["id"], "model": data["model"], "made_at": data["made_at"],
                  "checked": data["checked"], "rows": rows, "parts": parts, "aliases": aliases})
    if u["state"] == "live":
        db.forget_knowledge(f"manual:{u['file']}")
        knowledge.load_manual_knowledge(u["id"])


def find_code(u, code):
    """(entry, is it unclear) or (None, False)."""
    data, want = faults(u), knowledge.normalize_code(code)
    for name in ("codes", "unclear"):
        for c in data[name]:
            if knowledge.normalize_code(c["code"]) == want:
                return c, name == "unclear"
    return None, False


def save_code(u, old, entry):
    """Store a corrected code (old: its code before, "" for a new one). Returns False when another
    entry already has this code."""
    with _lock:
        before, _ = find_code(u, old) if old else (None, False)
        same = find_code(u, entry["code"])[0]
        if same and (not before or same["code"] != before["code"]):
            return False
        # The part a cause is about stays when its words did not change.
        known = {i["cause"]: i for i in (before or {}).get("causes", [])}
        first = next(iter(known.values()), {})
        for i, cause in enumerate(entry["causes"]):
            was = known.get(cause["cause"]) or (before["causes"][i] if before and i < len(before["causes"]) else first)
            cause.update({k: was[k] for k in ("part", "kind") if k in was})
        name = entry["description"] or entry["code"]
        slug = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")[:60]
        entry = {"concept_id": slug, "concept": name, "category": "other", **{
            k: v for k, v in (before or {}).items() if k in ("concept_id", "concept", "category") and v}, **entry, "warnings": []}
        data = faults(u)
        _drop(data, old)
        data["codes"] = sorted(data["codes"] + [entry], key=lambda c: (c["page"], knowledge.normalize_code(c["code"])))
        _save_codes(u, data)
        update(u["id"], missing=[m for m in u["missing"] if m != knowledge.normalize_code(entry["code"])])
        return True


def _drop(data, code):
    want = knowledge.normalize_code(code) if code else None
    for name in ("codes", "unclear"):
        data[name] = [c for c in data[name] if knowledge.normalize_code(c["code"]) != want]


def remove_code(u, code):
    with _lock:
        data = faults(u)
        _drop(data, code)
        _save_codes(u, data)


def read_again(uid, tables):
    """Copy the fault codes again from other pages (the list made before is replaced)."""
    u = get(uid)
    info = dict(u["info"], tables=extraction.clean_tables(tables, u["pages"]))
    switch_off(uid)
    start(uid, info=info, copied=False)


# ---------- In use, switched off, deleted ----------

def use(uid, info, user):
    """The admin's answers (name, brand, model, role, match) are stored and the manual is used from now on."""
    with _lock:
        u = get(uid)
        info = {**u["info"], **info}
        role = info["role"]
        meta = {"name": info["name"], "category": "", "brand": info["brand"], "model": info["model"], "module": u["module"],
                "uploaded": u["at"][:10]}
        if role.startswith("with:"):
            meta["goes_with"] = role[5:]
        elif role == "general":
            meta["document"] = True
        elif role == "part":
            meta["match"] = [{m["field"]: m["text"]} for m in info["match"]]
            meta["component"] = info["match"][0]["field"].rsplit("_", 1)[0]
        data = faults(u)
        data["checked"] = f"{user['name']}, {_now()[:10]}"
        _write(manuals.uploads_dir() / uid / "equipment.json", meta)
        u = update(uid, info=info, state="live", used_by=user["name"], used_at=_now())
        _save_codes(u, data)
        return u


def switch_off(uid):
    with _lock:
        u = get(uid)
        if u["state"] == "live":
            (manuals.uploads_dir() / uid / "equipment.json").unlink(missing_ok=True)
            db.forget_knowledge(f"manual:{u['file']}")
            update(uid, state="off")


def delete(uid):
    with _lock:
        switch_off(uid)
        _gone.add(uid)
        path = folder(uid)
        (path / "upload.json").unlink()
    shutil.rmtree(path, ignore_errors=True)


def bring(source):
    """Uploads of another MAD AI's data folder that are not here yet (app/merge.py). Returns how many."""
    here, n = {u["sha"] for u in list_all()}, 0
    for path in sorted(Path(source).glob("up-*")):
        try:
            u = json.loads((path / "upload.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        target = manuals.uploads_dir() / path.name
        if u["sha"] in here or target.exists():
            continue
        incoming = target.parent.with_name("manuals.incoming")  # not among the others before it is complete
        shutil.rmtree(incoming, ignore_errors=True)
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copytree(path, incoming)
        incoming.rename(target)
        if u["state"] in WORKING:
            update(u["id"], state="stopped")
        n += 1
    if n:
        knowledge.load_manual_knowledge()
    return n
