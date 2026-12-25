"""The owner's workflows and the fault code lists made from the manuals.

Workflows: files in workflows/ named <kind>.v<N>.md. At start-up every new file is stored in the
database as a new version (stored versions never change); a new highest version becomes active.

Fault codes: manuals/<equipment>/<manual>.faults.json, made by scripts/extract_fault_codes.py
from the manual's fault table. Each code also has a controller-neutral fault name ("concept") so
that the same fault on different controllers shares one problem tree.
"""

import functools
import json
import re

from . import db, manuals, modules

_FILE_NAME = re.compile(r"^(?P<kind>[a-z_]+)\.v(?P<version>\d+)\.md$")


def load_workflows():
    """Store every module's new workflow files as new versions (lift: workflows/, other modules:
    modules/<id>/workflows/). Returns a list of warnings to print."""
    warnings = []
    for module in modules.all_modules():
        warnings += _load_module_workflows(module["id"])
    return warnings


def _load_module_workflows(module_id):
    warnings = []
    folder = modules.workflows_dir(module_id)
    kinds = modules.workflow_kinds(module_id)
    for path in sorted(folder.glob("*.md")):
        m = _FILE_NAME.match(path.name)
        if not m:
            continue  # README.md and other notes
        version = int(m["version"])
        if m["kind"] not in kinds:
            warnings.append(f"{path.name}: unknown workflow kind '{m['kind']}', ignored")
            continue
        kind = modules.workflow_key(module_id, m["kind"])  # "rules" or "generator/rules"
        body = path.read_text(encoding="utf-8").strip()
        newest = max((w["version"] for w in db.list_workflows() if w["kind"] == kind), default=0)
        stored = db.get_workflow(kind, version)
        if stored:
            if stored["body"] != body:
                warnings.append(f"{folder.name}/{path.name} was edited after it was stored. Stored "
                                f"versions never change: save the edit as {m['kind']}.v{newest + 1}.md "
                                "instead.")
            continue
        title = body.splitlines()[0].lstrip("# ").strip() if body else path.name
        db.add_workflow(kind, version, title, body, "owner")
        if version > newest:  # the owner added a newer version: use it
            db.activate_workflow(db.get_workflow(kind, version)["id"])
    # A kind with versions but none active (should not happen): use its newest.
    for kind in (modules.workflow_key(module_id, k) for k in kinds):
        if not db.active_workflow(kind):
            versions = [w for w in db.list_workflows() if w["kind"] == kind]
            if versions:
                db.activate_workflow(versions[0]["id"])  # list is newest first
    return warnings


def load_starter_trees():
    """Starter trees (modules/<id>/trees/*.json, made by scripts/make_starter_trees.py and meant to
    be checked by a person): each becomes version 1 of its fault's saved tree when that fault has no
    tree yet. A corrected starter file (16 Dec: double questions split) becomes the next version,
    but only while the newest version is still the active starter: a tree learned from real cases,
    or one switched off on /admin/trees, is never replaced. Returns the number added."""
    added = 0
    for module in modules.all_modules():
        folder = modules.MODULES_DIR / module["id"] / "trees"
        for f in sorted(folder.glob("*.json")) if folder.exists() else []:
            t = json.loads(f.read_text(encoding="utf-8"))
            concept = modules.concept_id(module["id"], t["concept"])
            if db.has_tree(concept):
                newest = db.newest_tree(concept)
                if not (newest["source"] == "starter" and newest["active"]
                        and (newest["causes"], newest["opening"]) != (t["causes"], t["opening"])):
                    continue
            db.add_tree(concept, t.get("equipment_id", ""), "starter", t["causes"], t["opening"], None,
                        t["problem_name"], t.get("lang", "bn"))
            added += 1
    return added


# ---------- Knowledge from manuals (scripts/extract_knowledge.py) ----------

def knowledge_files(module=None):
    """[(equipment_id, data)] for every <manual>.knowledge.json (of one module, if given)."""
    out = []
    for folder in manuals.folders():
        if module and equipment_module(folder.name) != module:
            continue
        for f in sorted(folder.glob("*.knowledge.json")):
            out.append((folder.name, _read(str(f), f.stat().st_mtime)))
    return out


def equipment_module(equipment_id):
    """The module an equipment folder belongs to (its equipment.json "module"; lift if none)."""
    folder = manuals.folder(equipment_id)
    if not folder:
        return modules.DEFAULT
    meta = folder / "equipment.json"
    return _read(str(meta), meta.stat().st_mtime).get("module", modules.DEFAULT)


def load_manual_knowledge(only=None):
    """Put each manual's parts and problem rows (or only one equipment's) into the knowledge tables
    (insert or update), so they grow with every manual; rows a corrected list no longer has go away.
    Run at start-up and for a new upload."""
    for equipment_id, data in knowledge_files():
        if only and equipment_id != only:
            continue
        source = f"manual:{data['manual']}"
        module = equipment_module(equipment_id)
        for r in data["rows"]:
            db.save_knowledge(r["kind"], r["subject"], r["problem"], r.get("check_how", ""),
                              r["solution"], source, equipment_id, module)
        for p in data["parts"]:
            db.save_knowledge("part", p["part"], ", ".join(p["faults"]), "", "", source,
                              equipment_id, module)
        db.drop_old_manual_knowledge(source, equipment_id, {
            (r["kind"], r["subject"].strip(), r["problem"].strip()) for r in data["rows"]}
            | {("part", p["part"].strip(), ", ".join(p["faults"]).strip()) for p in data["parts"]})


def alias_groups(module=None):
    """Names that mean the same thing (from every manual of the module), lower-case. Names
    shorter than 3 letters ("AC", "PG") are left out: they would widen a search far too much."""
    groups = []
    for _, data in knowledge_files(module):
        for g in data.get("aliases", []):
            names = [n.lower() for n in g if len(n) >= 3]
            if len(names) >= 2:
                groups.append(names)
    return groups


def expand_query(query, module=None):
    """The query plus the other names of anything it mentions ("motherboard" also finds "MCB" and
    "main control board"), so manuals that use other names are found too."""
    low = f" {query.lower()} "
    extra = []
    for names in alias_groups(module):
        if any(re.search(rf"(?<![a-z0-9]){re.escape(n)}(?![a-z0-9])", low) for n in names):
            extra += [n for n in names if n not in low]
    return query + (" " + " ".join(dict.fromkeys(extra)) if extra else "")


def equipment_name(equipment_id):
    return (manuals.get_equipment(equipment_id) or {}).get("name", equipment_id)


# ---------- Component records (G6: how each part works and how to test it) ----------

COMPONENT_STATUS = {"needs_review": "NEEDS REVIEW", "verified": "VERIFIED", "rejected": "REJECTED"}


def record_hash(record):
    """A fingerprint of a record's content: an approval holds only for the text that was read."""
    import hashlib
    body = {k: v for k, v in record.items() if k not in ("status", "review")}
    return hashlib.sha256(json.dumps(body, sort_keys=True, ensure_ascii=False).encode()).hexdigest()[:16]


def components(module):
    """Every component record of a module (modules/<id>/components/*.json), each with its review
    status: "verified" or "rejected" when a person decided and the record is unchanged since,
    else "needs_review"."""
    folder = modules.MODULES_DIR / module / "components"
    if not folder.exists():
        return []
    reviews = db.component_reviews(module)
    out = []
    for f in sorted(folder.glob("*.json")):
        data = _read(str(f), f.stat().st_mtime)
        for r in data.get("records", []):
            rev = reviews.get(r.get("id", ""))
            h = record_hash(r)
            status = rev["status"] if rev and rev["content_hash"] == h else "needs_review"
            out.append(dict(r, status=status, review=rev, hash=h, system_title=data.get("title", "")))
    return out


def _component_line(r):
    """One component record as a short text for the diagnosis AI."""
    bt, et = r.get("basic_test", {}), r.get("expert_test", {})
    steps = lambda t: " ".join(f"{i}) {s}" for i, s in enumerate(t.get("steps", []), 1))
    return (f"[component record, {COMPONENT_STATUS.get(r['status'], r['status'])}, general knowledge] "
            f"{r['name']}" + (f" (also: {', '.join(r['aliases'])})" if r.get("aliases") else "")
            + f" | function: {r.get('function', '')} | fails: {'; '.join(r.get('failure_modes', []))}"
            + f" | not the part when: {r.get('not_the_part', '')}"
            + f" | BASIC TEST (tools: {', '.join(bt.get('tools', [])) or 'none'}): {steps(bt)} PASS: {bt.get('pass', '')}"
            + f" FAIL means: {bt.get('fail_means', '')}"
            + f" | EXPERT TEST ({', '.join(et.get('instruments', et.get('tools', [])))}): {steps(et)} PASS: {et.get('pass', '')}"
            + f" FAIL means: {et.get('fail_means', '')}"
            + f" | applies to: {r.get('applies_to', '')} | safety: {'; '.join(r.get('safety', []))}")[:2200]


# ---------- Generic knowledge tables and experience (the client's Source 1) ----------

def _words(text):
    return {w for w in re.findall(r"[a-z0-9\u0980-\u09ff]+", (text or "").lower()) if len(w) > 2}


def search_knowledge(query, equipment_id="", limit=8, module=None):
    """Keyword search over the knowledge tables (physical, electrical, parts, other questions),
    every controller's fault codes and the experience of finished cases. Entries from another
    controller are labelled so: ideas, never facts about this machine. Returns text lines."""
    ids = [equipment_id] if isinstance(equipment_id, str) else list(equipment_id or [])
    module = (module or equipment_module(ids[0])) if ids else module
    want = _words(expand_query(query, module))
    if not want:
        return []
    other = lambda eq: (f"OTHER {'CONTROLLER' if module in (None, modules.DEFAULT) else 'EQUIPMENT'} "
                        f"{equipment_name(eq)}, idea only; " if eq and ids and eq not in ids else "")
    hits = []
    for r in components(module) if module else []:  # G6: how parts work and how to test them
        if r["status"] == "rejected":
            continue
        text = f"{r['name']} {' '.join(r.get('aliases', []))} {r.get('function', '')} " \
               f"{' '.join(r.get('failure_modes', []))} {' '.join(r.get('symptoms', []))}"
        score = len(want & _words(text))
        if score:
            # The part's own name counts double: "fuel filter test" should find the filter first.
            score += 2 * len(want & _words(r["name"] + " " + " ".join(r.get("aliases", []))))
            hits.append((score, _component_line(r)))
    for eq, data in fault_files(module=module):
        for c in data["codes"]:
            text = f"{c['code']} {c['description']} {c.get('concept', '')} " + " ".join(
                f"{i['cause']} {i['solution']}" for i in c["causes"])
            score = len(want & _words(text))
            if score:
                hits.append((score, f"[{other(eq)}fault code of {equipment_name(eq)}, manual page "
                             f"{c['page']}] {c['code']} {c['description']} (shared fault: "
                             f"{c.get('concept', '-')}) | causes: "
                             + "; ".join(i["cause"] for i in c["causes"])[:400]))
    for r in db.list_knowledge(module=module):
        text = f"{r['subject']} {r['problem']} {r['check_how']} {r['solution']}"
        score = len(want & _words(text))
        if score:
            hits.append((score, f"[{other(r['equipment_id'])}{r['kind']} table, {r['source']}] {r['subject']}"
                         + (f" | problem: {r['problem']}" if r["problem"] else "")
                         + (f" | how to check: {r['check_how']}" if r["check_how"] else "")
                         + (f" | solution: {r['solution']}" if r["solution"] else "")))
    for r in db.list_experience(module=module):
        causes = "; ".join(c["cause"] for c in r["causes"])
        text = f"{r['concept_id']} {r['fault_code']} {causes} {r['fix']} {r['real_cause']}"
        score = len(want & _words(text))
        if score:
            hits.append((score, f"[experience, case {r['case_id']}] {r['fault_code'] or r['concept_id']}"
                         f" | causes found: {causes or '-'} | solved: {r['result'] or '?'}"
                         + (f" | real cause: {r['real_cause']}" if r["real_cause"] else "")
                         + (f" | steps done: {' / '.join(r['fix'].splitlines())[:300]}" if r["fix"] else "")))
    hits.sort(key=lambda h: -h[0])
    return [h[1] for h in hits[:limit]]


# ---------- Fault codes ----------

def normalize_code(code):
    """'e 42', 'E042', 'E-42' -> 'E42', so spoken or typed codes match the manual's."""
    m = re.match(r"^\s*([A-Za-z]*)[\s\-_]*0*(\d+)\s*$", str(code))
    if not m:
        return str(code).strip().upper()
    return f"{m[1].upper()}{int(m[2]):02d}" if m[1] else str(int(m[2]))


@functools.lru_cache(maxsize=64)
def _read(path, mtime):  # mtime in the key: an updated file is read again
    return json.loads(open(path, encoding="utf-8").read())


def fault_files(equipment_id=None, module=None):
    """[(equipment_id, data)] for every fault code file (one equipment, one module, or all).
    Concept ids of other modules than lift get the module in front (modules.concept_id), so a
    generator fault never shares a saved tree with a lift fault."""
    ids = [equipment_id] if isinstance(equipment_id, str) else list(equipment_id or [])
    folders = list(filter(None, map(manuals.folder, ids))) if ids else manuals.folders()
    out = []
    for folder in folders:
        mod = equipment_module(folder.name)
        if module and mod != module:
            continue
        for f in sorted(folder.glob("*.faults.json")):
            data = _read(str(f), f.stat().st_mtime)
            if mod != modules.DEFAULT:
                data = dict(data, codes=[dict(c, concept_id=modules.concept_id(mod, c.get("concept_id", "")))
                                         for c in data["codes"]])
            out.append((folder.name, data))
    return out


def fault_codes(equipment_id):
    """Every fault code of one equipment, in manual order."""
    return [c for _, data in fault_files(equipment_id) for c in data["codes"]]


def find_fault(equipment_id, code):
    """The fault code entry for this equipment, or None."""
    want = normalize_code(code)
    return next((c for c in fault_codes(equipment_id) if normalize_code(c["code"]) == want), None)


def concepts(module=None):
    """{concept_id: {"concept", "category", "codes": [(equipment_id, code), ...]}} over all
    equipment (of one module, if given): the shared fault names, so a new manual reuses them."""
    out = {}
    for equipment_id, data in fault_files(module=module):
        for c in data["codes"]:
            if not c.get("concept_id"):
                continue
            entry = out.setdefault(c["concept_id"], {"concept": c["concept"],
                                                     "category": c["category"], "codes": []})
            entry["codes"].append((equipment_id, c["code"]))
    return out
