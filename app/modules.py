"""Modules: Elevator, Generator, and later others (docs/PLAN_V3_MODULES.md, G1).

Each kind of equipment is a module with its own AI instructions, workflows, manuals and
knowledge, so a generator case never uses lift knowledge and the other way round. One folder per
module: modules/<id>/module.json (names, workflow kinds, emergency text, ...) plus optional text
files that replace the lift's built-in instructions:

    prompt.md       the diagnosis instructions (lift: prompts.DIAGNOSIS_SYSTEM)
    topic.md        the topic filter (lift: prompts.TOPIC_CHECK_SYSTEM)
    internet.md     the internet search instructions (lift: prompts.INTERNET_SYSTEM)
    summary.md      the case summary instructions (lift: prompts.SUMMARY_SYSTEM)
    escalation.md   the manufacturer email instructions (lift: prompts.ESCALATION_SYSTEM)
    match_cause.md  the real-cause matching instructions (lift: prompts.MATCH_CAUSE_SYSTEM)

The lift module keeps its instructions in prompts.py, word for word as before, and its workflows
in workflows/. Read once at start-up: restart the app after changing a module file.
"""

import functools
import json

from . import config
from .i18n import lang

MODULES_DIR = config.ROOT / "modules"
DEFAULT = "lift"  # cases and data made before modules existed are lift data


@functools.lru_cache(maxsize=None)
def _load():
    out = {}
    if MODULES_DIR.exists():
        for f in sorted(MODULES_DIR.glob("*/module.json")):
            data = json.loads(f.read_text(encoding="utf-8"))
            data["id"] = f.parent.name
            out[data["id"]] = data
    if DEFAULT not in out:  # the app always has the lift module
        out[DEFAULT] = {"id": DEFAULT, "name": "লিফট", "name_en": "Elevator", "order": 1,
                        "workflows_dir": "workflows", "word": "lift",
                        "workflow_kinds": ["rules", "error_code", "physical", "electrical", "general"],
                        "fault_workflows": ["error_code", "physical", "electrical"]}
    return out


def all_modules():
    """Every module, in menu order."""
    return sorted(_load().values(), key=lambda m: (m.get("order", 99), m["id"]))


def get(module_id):
    """The module's settings (the lift module for an unknown or empty id)."""
    return _load().get(module_id or DEFAULT) or _load()[DEFAULT]


def text(module_id, name):
    """A module's own instruction file (for example "prompt.md"), or None when it has none.
    The server's country and emergency number are filled in (same text every request)."""
    if (module_id or DEFAULT) == DEFAULT:
        return None
    path = MODULES_DIR / module_id / name
    if not path.exists():
        return None
    return (path.read_text(encoding="utf-8").strip()
            .replace("__COUNTRY__", config.COUNTRY)
            .replace("__EMERGENCY_NUMBER__", config.EMERGENCY_NUMBER))


def workflow_kinds(module_id):
    return tuple(get(module_id)["workflow_kinds"])


def fault_workflows(module_id):
    """Workflows that diagnose a fault (they need a problem tree)."""
    return tuple(get(module_id)["fault_workflows"])


def problem_workflows(module_id):
    """Fault workflows for a problem without a fault code (lift: physical, electrical)."""
    return tuple(k for k in fault_workflows(module_id) if k != "error_code")


def workflow_key(module_id, kind):
    """How a workflow kind is stored in the database: the lift's kinds keep their old names
    ("rules"), other modules' kinds get the module in front ("generator/rules")."""
    return kind if (module_id or DEFAULT) == DEFAULT else f"{module_id}/{kind}"


def workflows_dir(module_id):
    return config.ROOT / get(module_id).get("workflows_dir", f"modules/{module_id}/workflows")


def concept_id(module_id, cid):
    """A shared fault name's id inside its module: lift ids stay as they were, other modules'
    ids get the module in front, so a generator fault never shares a saved tree with a lift
    fault of the same name."""
    if not cid or (module_id or DEFAULT) == DEFAULT:
        return cid
    return cid if cid.startswith(f"{module_id}:") else f"{module_id}:{cid}"


def problem_prefix(module_id):
    """Start of the ids of problems without a fault code ("p-door-does-not-close")."""
    return concept_id(module_id, "p-")


def word(module_id):
    """What the equipment is called in the AI's short notes ("lift", "generator")."""
    return get(module_id).get("word", "equipment")


def _json_file(module_id, name):
    path = MODULES_DIR / (module_id or DEFAULT) / name
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}


def local(data, key, default=""):
    """A text of a module file in the app's language: "key" is Bangla, "key_en" English. A text
    without an English twin is the same in both."""
    return (data.get(f"{key}_en") if lang() == "en" else None) or data.get(key, default)


def record_fields(module_id):
    """The fields of a machine's record (modules/<id>/record.json), each with its suggestions
    from catalog.json: [{"title", "fields": [{"key", "label", "unit", "important", "options"}]}]."""
    catalog = _json_file(module_id, "catalog.json")
    groups = _json_file(module_id, "record.json").get("groups", [])
    return [{"title": local(g, "title"), "fields": [dict(f, options=catalog.get(f.get("list", ""), []))
                                            for f in g["fields"]]} for g in groups]


def field_labels(module_id):
    """{key: "label (unit)"} of every record field."""
    return {f["key"]: f["label"] + (f" ({f['unit']})" if f.get("unit") else "")
            for g in record_fields(module_id) for f in g["fields"]}


def units(module_id):
    """How the module names its machines ({"label", "title", "title_en", "placeholder", "required"}), or
    None when cases are not about one numbered machine (lifts for now)."""
    return get(module_id).get("units")


def case_statuses(module_id):
    """The module's own case statuses for the end of a case: [{"value", "label", "fixed"}]."""
    return [dict(s, label=local(s, "label")) for s in get(module_id).get("case_statuses", [])]


def public(module_id):
    """What the phone app needs to know about a module, in the app's language."""
    m = get(module_id)
    u = m.get("units")
    return {"id": m["id"], "name": local(m, "name", m["id"]), "icon": m.get("icon", ""),
            "units": dict(u, title=local(u, "title", u["label"]), placeholder=local(u, "placeholder")) if u else None,
            "record": record_fields(module_id) if u else [], "case_statuses": case_statuses(module_id),
            **{k: local(m, k) for k in ("site_placeholder", "notice", "verify_question", "new_method_question")},
            "start_situation": bool(m.get("start_situation")), "emergency": local(m, "emergency", [])}
