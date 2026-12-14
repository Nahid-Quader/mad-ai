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


def record_fields(module_id):
    """The fields of a machine's record (modules/<id>/record.json), each with its suggestions
    from catalog.json: [{"title", "fields": [{"key", "label", "unit", "important", "options"}]}]."""
    catalog = _json_file(module_id, "catalog.json")
    groups = _json_file(module_id, "record.json").get("groups", [])
    return [{"title": g["title"], "fields": [dict(f, options=catalog.get(f.get("list", ""), []))
                                            for f in g["fields"]]} for g in groups]


def field_labels(module_id):
    """{key: "label (unit)"} of every record field."""
    return {f["key"]: f["label"] + (f" ({f['unit']})" if f.get("unit") else "")
            for g in record_fields(module_id) for f in g["fields"]}


def units(module_id):
    """How the module names its machines ({"label", "label_bn", "placeholder", "required"}), or
    None when cases are not about one numbered machine (lifts for now)."""
    return get(module_id).get("units")


def public(module_id):
    """What the phone app needs to know about a module."""
    m = get(module_id)
    return {"id": m["id"], "name": m.get("name", m["id"]), "name_en": m.get("name_en", ""),
            "icon": m.get("icon", ""), "site_placeholder": m.get("site_placeholder", ""),
            "notice": m.get("notice", ""), "emergency": m.get("emergency", []),
            "units": m.get("units"), "record": record_fields(module_id) if m.get("units") else [],
            "case_statuses": m.get("case_statuses", []), "verify_question": m.get("verify_question", ""),
            "new_method_question": m.get("new_method_question", "")}
