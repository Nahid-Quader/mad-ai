"""Pluggable manual library, with a small page search.

Each equipment model is one folder inside manuals/:

    manuals/
      smile3000/
        equipment.json                   -> {"name": ..., "category": ..., "brand": ..., "model": ...}
        Smile3000-User-Manual-EN.pdf     -> the manual (English is fine)
        Smile3000-User-Manual-EN.manual.json  -> made by scripts/prepare_manual.py

The AI never gets a whole manual (too expensive). It gets the table of contents, searches the
pages with keywords (search_pages) and reads only the pages it needs (page_blocks).
Add a folder, run the prepare script, restart the app, and the model appears in the list.

Manuals an admin uploads (app/uploads.py) are the same kind of folder in DATA_DIR/manuals/. A folder
counts only while it has its equipment.json: an upload gets it with "Use this manual" and loses it
when it is switched off.
"""

import json
import math
import re
from functools import lru_cache

from . import config

MAX_PAGES_PER_READ = 6


@lru_cache(maxsize=32)
def _load(path_str: str, mtime: float) -> dict:
    with open(path_str, encoding="utf-8") as f:
        m = json.load(f)
    m["lower"] = [p.lower() for p in m["pages"]]  # for searching
    return m


def _ids(equipment_id):
    """One equipment id, or a list of them (a generator case: its own entry plus the manuals of
    its parts, G7)."""
    return [equipment_id] if isinstance(equipment_id, str) else list(equipment_id or [])


def uploads_dir():
    return config.DATA_DIR / "manuals"


def any_folder(equipment_id):
    """The folder of this id, in use or not (old cases still show the pages they cited), or None."""
    if re.fullmatch(r"[\w-][\w.-]*", str(equipment_id or "")):
        for root in (config.MANUALS_DIR, uploads_dir()):
            if (root / equipment_id).is_dir():
                return root / equipment_id
    return None


def folder(equipment_id):
    """The folder of an equipment in use, or None."""
    found = any_folder(equipment_id)
    return found if found and (found / "equipment.json").exists() else None


def folders():
    """Every equipment folder in use: those of the app and those an admin uploaded."""
    found = {}
    for root in (config.MANUALS_DIR, uploads_dir()):
        for p in sorted(root.iterdir()) if root.exists() else []:
            if (p / "equipment.json").exists():
                found.setdefault(p.name, p)
    return [found[name] for name in sorted(found)]


def _manuals(equipment_id):
    out = []
    for eid in _ids(equipment_id):
        if found := folder(eid):
            out += [_load(str(p), p.stat().st_mtime) for p in sorted(found.glob("*.manual.json"))]
    return out


def _norm(text):
    return re.sub(r"[^a-z0-9]+", "", str(text or "").lower())


def component_matches(module, record):
    """Equipment folders of part manuals (G7) that fit this machine's record. A part manual's
    equipment.json has "component" (controller, engine, avr, alternator, ats, ...) and "match":
    a list of alternatives, each {record field: text}; an alternative fits when every field's value
    contains its text (spaces, dashes and capitals ignored). Example for a DSE7320 manual:
    "match": [{"controller_model": "7320"}, {"controller_model": "7310"}]."""
    return [e["id"] for e in list_equipment()
            if e["module"] == module and e.get("component") and fits(e.get("match"), record)]


def fits(match, record):
    values = {k: _norm(v.get("value") if isinstance(v, dict) else v) for k, v in (record or {}).items()}
    return any(alt and all(_norm(t) and _norm(t) in values.get(f, "") for f, t in alt.items()) for alt in match or [])


def case_ids(case):
    """The equipment ids whose manuals are "this machine's" for a case: the case's equipment, the
    documents an admin added to it, and for a numbered machine (a generator) the manuals of its parts
    that fit its record (G7)."""
    ids = [case["equipment_id"]]
    ids += [e["id"] for e in list_equipment() if e["goes_with"] == ids[0]]
    if case.get("unit_id"):
        from . import db  # here: db is only needed for cases with a machine record
        unit = db.get_unit(case.get("module") or "lift", case["unit_id"])
        if unit:
            ids += [i for i in component_matches(case.get("module"), unit["record"]) if i not in ids]
    return ids


def list_equipment():
    items = []
    for folder in folders():
        manuals = sorted(folder.glob("*.manual.json"))
        meta = json.loads((folder / "equipment.json").read_text(encoding="utf-8"))
        if not manuals and not meta.get("general"):
            continue  # no manual prepared yet (run scripts/prepare_manual.py)
        items.append(
            {
                "id": folder.name,
                "name": meta.get("name", folder.name),
                "category": meta.get("category", ""),
                "brand": meta.get("brand", ""),
                "model": meta.get("model", ""),
                "notes": meta.get("notes", ""),
                "is_sample": bool(meta.get("is_sample", False)),
                # Which module it belongs to (lift when not given). "general": any make of the
                # module's equipment, usable without a manual of its own (G1).
                "module": meta.get("module", "lift"),
                "general": bool(meta.get("general", False)),
                # A part manual (G7): which part it is for and which records it fits.
                "component": meta.get("component", ""),
                "match": meta.get("match", []),
                # Uploads: an extra document of another entry (its id), or a general one (ideas only).
                "goes_with": meta.get("goes_with", ""),
                "document": bool(meta.get("document", False)),
                "manuals": [m.name.replace(".manual.json", ".pdf") for m in manuals],
            }
        )
    return items


def get_equipment(equipment_id):
    for item in list_equipment():
        if item["id"] == equipment_id:
            return item
    return None


def other_label(equipment):
    """How the AI sees a source that is not this machine's manual."""
    return ("GENERAL DOCUMENT " if equipment.get("document") else "OTHER CONTROLLER ") + equipment["name"]


def _section(manual, page):
    """Heading of the table-of-contents section a page belongs to."""
    title = ""
    for entry in manual["contents"]:
        if entry["page"] <= page:
            title = entry["title"]
    return title


def manual_map(equipment_id):
    """Short text the AI always sees: which manuals exist and their table of contents."""
    parts = []
    if not _manuals(equipment_id):
        if isinstance(equipment_id, str) and (get_equipment(equipment_id) or {}).get("general"):
            return ("This is a general entry for any make. The app note lists the manuals prepared "
                    "for this machine's parts (search_manual scope \"this\" searches them); scope "
                    "\"other\" searches the other manuals of this kind of equipment (ideas only).")
        return ("No manual is prepared for this equipment. search_manual with scope \"other\" "
                "searches the other manuals of this kind of equipment (ideas only).")
    for m in _manuals(equipment_id):
        parts.append(f"Manual: {m['file']} ({len(m['pages'])} pages)")
        if m["contents"]:
            parts.append("Table of contents (title - first page):")
            parts += [f"  {e['title']} - p{e['page']}" for e in m["contents"]]
    return "\n".join(parts)


_WORD = re.compile(r"[a-z0-9]+(?:[-./][a-z0-9]+)*")
_STOP = {"the", "and", "for", "with", "how", "what", "when", "why", "does", "not", "are", "is",
         "of", "to", "in", "on", "a", "an", "or", "be", "it", "this", "that", "by", "at", "as"}


def search_pages(equipment_id, query, limit=8, scope="this"):
    """Simple keyword ranking (like a tiny search engine): rare words count more, pages that
    match more of the words rank higher. scope "other": the manuals of every OTHER controller
    (another manual may cover what this one does not). Names that mean the same thing are
    searched too ("motherboard" also finds "MCB"). Returns [(manual_file, page, section, snippet)]."""
    from . import knowledge  # here: knowledge imports this module's neighbours at start-up
    query = knowledge.expand_query(query, (get_equipment(_ids(equipment_id)[0]) or {}).get("module"))
    terms = [t for t in dict.fromkeys(_WORD.findall(query.lower())) if t not in _STOP]
    if not terms:
        return []
    patterns = {t: re.compile(r"(?<![a-z0-9])" + re.escape(t) + r"(?![a-z0-9])") for t in terms}
    ids = _ids(equipment_id)
    if scope == "other":  # the other manuals of the same module only (G1)
        module = (get_equipment(ids[0]) or {}).get("module", "lift")
        manuals = [m for e in list_equipment() if e["id"] not in ids and e["module"] == module
                   for m in _manuals(e["id"])]
    else:
        manuals = _manuals(equipment_id)
    all_pages = [(m, i) for m in manuals for i in range(len(m["pages"]))]
    counts = {t: [len(patterns[t].findall(m["lower"][i])) for m, i in all_pages] for t in terms}
    n = len(all_pages)
    idf = {t: math.log(1 + n / (1 + sum(1 for c in counts[t] if c))) for t in terms}
    scored = []
    for k, (m, i) in enumerate(all_pages):
        hits = [t for t in terms if counts[t][k]]
        if hits:
            score = sum(idf[t] * (1 + math.log(counts[t][k])) for t in hits) * len(hits)
            scored.append((score, m, i, hits))
    scored.sort(key=lambda s: -s[0])
    results = []
    for _, m, i, hits in scored[:limit]:
        results.append((m["file"], i + 1, _section(m, i + 1), _snippet(m["pages"][i], hits)))
    return results


def _snippet(text, hits):
    """The line that matches the most search words, with its neighbours, squeezed to ~240 chars."""
    lines = text.splitlines()
    best = max(range(len(lines)), key=lambda j: sum(h in lines[j].lower() for h in hits), default=0)
    around = " ".join(" ".join(lines[j].split()) for j in range(max(0, best - 1), min(len(lines), best + 2)))
    return around[:240]


# ---------- Page pictures for technicians (made by scripts/prepare_page_images.py) ----------

def _manual_pdf(equipment_id, doc, lang):
    """The PDF to show: the cited manual itself, or its Bangla translation (lang='bn')."""
    folder = any_folder(equipment_id)
    if not folder:
        return None
    pdfs = {p.name: p for p in folder.glob("*.pdf")}  # only real files in this folder are allowed
    if doc not in pdfs:
        return None
    if lang == "bn":
        meta_file = folder / "equipment.json"
        meta = json.loads(meta_file.read_text(encoding="utf-8")) if meta_file.exists() else {}
        doc = meta.get("bangla_manual", {}).get(doc, "")
        return pdfs.get(doc)
    return pdfs[doc]


def page_image(equipment_id, doc, lang, page):
    pdf = _manual_pdf(equipment_id, doc, lang)
    if pdf is None:
        return None
    img = pdf.with_suffix(".pages") / f"p{int(page):04d}.jpg"
    return img if img.exists() else None


@lru_cache(maxsize=8)
def _lines(path_str: str, mtime: float):
    with open(path_str, encoding="utf-8") as f:
        return json.load(f)


_TOKEN = re.compile(r"[ঀ-৿]+|[a-z0-9][a-z0-9/.\-]*")
# Common Bangla words that say nothing about the content ("check", "whether", "and", ...).
_BN_STOP = {"করুন", "কি", "না", "ও", "এবং", "আছে", "হয়", "হলে", "যে", "এই", "সেই", "থেকে", "জন্য",
            "দিয়ে", "করে", "পরীক্ষা", "দেখুন", "ঠিক", "কিনা", "কি না", "বা", "আর", "তা", "এটি", "হবে",
            "সময়", "যদি", "তাহলে", "অথবা", "এর", "কোন", "কোনো", "একটি", "ম্যানুয়াল", "অনুযায়ী"}


def _tokens(text):
    return [t for t in _TOKEN.findall(text.lower()) if len(t) > 1 and t not in _BN_STOP and t not in _STOP]


def _same(a, b):
    # Bangla words change their endings (দরজা, দরজার, দরজায়): treat a shared start as a match.
    return a == b or (min(len(a), len(b)) >= 3 and (a.startswith(b) or b.startswith(a)))


def highlight(equipment_id, doc, lang, page, text, max_lines=6):
    """Boxes [x0, y0, x1, y1] (fractions of the page) around the lines that best match `text`,
    the AI's step. A simple word match: rarer words and codes (E42, P11-00) count more."""
    pdf = _manual_pdf(equipment_id, doc, lang)
    lines_file = pdf.with_suffix(".lines.json") if pdf else None
    if not lines_file or not lines_file.exists():
        return []
    pages = _lines(str(lines_file), lines_file.stat().st_mtime)
    if not 1 <= page <= len(pages):
        return []
    lines = pages[page - 1]
    want = list(dict.fromkeys(_tokens(text)))
    if not want or not lines:
        return []
    line_tokens = [_tokens(ln[4]) for ln in lines]
    n = len(lines)
    weight = {}
    for w in want:
        df = sum(1 for toks in line_tokens if any(_same(w, t) for t in toks))
        if df:
            weight[w] = math.log(1 + n / df) * (2.0 if any(ch.isdigit() for ch in w) else 1.0)
    scores = [sum(weight[w] for w in weight if any(_same(w, t) for t in toks)) for toks in line_tokens]
    best = max(scores)
    if best < 2.0:  # too weak to point at anything: show the page without a highlight
        return []
    picked = sorted(sorted(range(n), key=lambda i: -scores[i])[:max_lines])
    picked = [i for i in picked if scores[i] >= 0.6 * best]
    # Merge lines that sit next to each other into one box.
    boxes = []
    for i in picked:
        x0, y0, x1, y1 = lines[i][:4]
        if boxes and y0 - boxes[-1][3] < 0.02 and i - boxes[-1][4] <= 2:
            b = boxes[-1]
            boxes[-1] = [min(b[0], x0), b[1], max(b[2], x1), max(b[3], y1), i]
        else:
            boxes.append([x0, y0, x1, y1, i])
    return [b[:4] for b in boxes]


def resolve_manual(equipment_id, manual_file):
    """The manual file a read_pages call meant (the AI may get the name slightly wrong)."""
    files = [m["file"] for m in _manuals(equipment_id)]
    if manual_file in files:
        return manual_file
    return files[0] if len(files) == 1 else None


def manual_owner(manual_file):
    """The equipment id whose folder holds this manual file, or None."""
    for e in list_equipment():
        if any(m["file"] == manual_file for m in _manuals(e["id"])):
            return e["id"]
    return None


def page_blocks(equipment_id, manual_file, pages):
    """search_result blocks (one per page) for a tool result, with citations on.
    The page number is kept in `source`, so citations can be turned back into page references.
    A page of ANOTHER controller's manual is labelled so: ideas only, not this machine's facts."""
    manuals = _manuals(equipment_id)
    m = next((x for x in manuals if x["file"] == manual_file), None)
    other = None
    if m is None:
        owner = manual_owner(manual_file)
        if owner and owner not in _ids(equipment_id):
            other = get_equipment(owner)
            m = next(x for x in _manuals(owner) if x["file"] == manual_file)
    if m is None and len(manuals) == 1:
        m = manuals[0]  # the AI gave a slightly wrong file name; there is only one manual anyway
    if m is None:
        raise ValueError(f"unknown manual {manual_file!r}; use one of {[x['file'] for x in manuals]}")
    blocks = []
    for p in list(dict.fromkeys(pages))[:MAX_PAGES_PER_READ]:
        if not 1 <= p <= len(m["pages"]):
            raise ValueError(f"page {p} does not exist (the manual has {len(m['pages'])} pages)")
        section = _section(m, p)
        blocks.append({
            "type": "search_result",
            "source": f"{m['file']}#page={p}",
            "title": (f"{other_label(other)} (ideas only, not this machine's facts): " if other else "")
                     + f"{m['file']}, page {p}" + (f" ({section})" if section else ""),
            "content": [{"type": "text", "text": m["pages"][p - 1] or "(no text on this page)"}],
            # Off on purpose: with automatic citations the AI copies the manual's English sentences.
            # It writes [পৃষ্ঠা N] after each step instead; ai.py checks the page was really read.
            "citations": {"enabled": False},
        })
    return blocks
