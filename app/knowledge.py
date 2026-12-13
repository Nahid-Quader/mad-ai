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

from . import config, db

WORKFLOWS_DIR = config.ROOT / "workflows"
WORKFLOW_KINDS = ("rules", "error_code", "physical", "electrical", "general")
_FILE_NAME = re.compile(r"^(?P<kind>[a-z_]+)\.v(?P<version>\d+)\.md$")


def load_workflows():
    """Store new workflow files as new versions. Returns a list of warnings to print."""
    warnings = []
    for path in sorted(WORKFLOWS_DIR.glob("*.md")):
        m = _FILE_NAME.match(path.name)
        if not m:
            continue  # README.md and other notes
        kind, version = m["kind"], int(m["version"])
        if kind not in WORKFLOW_KINDS:
            warnings.append(f"{path.name}: unknown workflow kind '{kind}', ignored")
            continue
        body = path.read_text(encoding="utf-8").strip()
        newest = max((w["version"] for w in db.list_workflows() if w["kind"] == kind), default=0)
        stored = db.get_workflow(kind, version)
        if stored:
            if stored["body"] != body:
                warnings.append(f"{path.name} was edited after it was stored. Stored versions never "
                                f"change: save the edit as {kind}.v{newest + 1}.md instead.")
            continue
        title = body.splitlines()[0].lstrip("# ").strip() if body else path.name
        db.add_workflow(kind, version, title, body, "owner")
        if version > newest:  # the owner added a newer version: use it
            db.activate_workflow(db.get_workflow(kind, version)["id"])
    # A kind with versions but none active (should not happen): use its newest.
    for kind in WORKFLOW_KINDS:
        if not db.active_workflow(kind):
            versions = [w for w in db.list_workflows() if w["kind"] == kind]
            if versions:
                db.activate_workflow(versions[0]["id"])  # list is newest first
    return warnings


# ---------- Generic knowledge tables and experience (the client's Source 1) ----------

def _words(text):
    return {w for w in re.findall(r"[a-z0-9\u0980-\u09ff]+", (text or "").lower()) if len(w) > 2}


def search_knowledge(query, limit=8):
    """Keyword search over the knowledge tables (physical, electrical, parts, other questions)
    and the experience of finished cases. Returns text lines, best first."""
    want = _words(query)
    if not want:
        return []
    hits = []
    for r in db.list_knowledge():
        text = f"{r['subject']} {r['problem']} {r['check_how']} {r['solution']}"
        score = len(want & _words(text))
        if score:
            hits.append((score, f"[{r['kind']} table, {r['source']}] {r['subject']}"
                         + (f" | problem: {r['problem']}" if r["problem"] else "")
                         + (f" | how to check: {r['check_how']}" if r["check_how"] else "")
                         + (f" | solution: {r['solution']}" if r["solution"] else "")))
    for r in db.list_experience():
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


def fault_files(equipment_id=None):
    """[(equipment_id, data)] for every fault code file (one equipment, or all)."""
    folders = ([config.MANUALS_DIR / equipment_id] if equipment_id
               else sorted(p for p in config.MANUALS_DIR.iterdir() if p.is_dir()))
    out = []
    for folder in folders:
        for f in sorted(folder.glob("*.faults.json")):
            out.append((folder.name, _read(str(f), f.stat().st_mtime)))
    return out


def fault_codes(equipment_id):
    """Every fault code of one equipment, in manual order."""
    return [c for _, data in fault_files(equipment_id) for c in data["codes"]]


def find_fault(equipment_id, code):
    """The fault code entry for this equipment, or None."""
    want = normalize_code(code)
    return next((c for c in fault_codes(equipment_id) if normalize_code(c["code"]) == want), None)


def concepts():
    """{concept_id: {"concept", "category", "codes": [(equipment_id, code), ...]}} over all
    equipment: the shared fault names, so a new manual reuses them."""
    out = {}
    for equipment_id, data in fault_files():
        for c in data["codes"]:
            if not c.get("concept_id"):
                continue
            entry = out.setdefault(c["concept_id"], {"concept": c["concept"],
                                                     "category": c["category"], "codes": []})
            entry["codes"].append((equipment_id, c["code"]))
    return out
