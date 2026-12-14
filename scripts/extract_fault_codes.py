"""Make the fault code list of a manual: every code with its causes and solutions, plus a
controller-neutral fault name (concept) so the same fault on different controllers shares one
problem tree.

Why: the app needs to know a controller's fault codes as data (to find the saved tree for a code,
and later to compare controllers). The manual's fault table is read once by the AI and saved;
a person then checks the list (the admin page shows it: /admin/knowledge?code=...).

Usage (once per manual, after prepare_manual.py; give the pages of the fault table):
    .venv/bin/python scripts/extract_fault_codes.py manuals/smile3000/Smile3000-User-Manual-EN.manual.json --pages 184-203

Writes <name>.faults.json next to the manual. Costs a few US cents with Haiku. Restart the app
afterwards. Add --force to make the list again (a checked list is then replaced: check again).
"""

import argparse
import concurrent.futures
import json
import re
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import anthropic  # noqa: E402

from app import knowledge  # noqa: E402

CHUNK = 2  # fault table pages per AI call (small, so a call never runs out of room)

CATEGORIES = ["drive_motor", "encoder", "brake", "power_supply", "safety_circuit", "door",
              "position_leveling", "speed", "communication", "load_weighing", "controller",
              "parameter_setup", "temperature", "other"]

EXTRACT_SYSTEM = """\
You copy fault code tables from elevator controller manuals into data, exactly. The page text \
comes from a PDF with the table columns kept by spacing: fault code, fault description, possible \
cause, solution, level. Wrapped lines of one cell are spread over several lines, and the code \
label is often printed in the middle of its row, so read the columns by their position.

Rules:
- Copy the words exactly as printed (English). Only join wrapped lines of the same cell. Keep \
numbering such as ① ② and keep values, parameter names and terminal names unchanged. Never \
summarise, translate, correct or add anything.
- One entry per fault code. A code with several possible causes gets one cause item each, with \
the solution printed next to that cause. If a cause names a subcode ("Subcode 3: ..."), put the \
number in "subcode" and the rest in "cause"; otherwise subcode is "".
- One solution cell often sits next to several causes or subcodes (it is printed once, beside \
the group). Then repeat that solution in full for every cause it belongs to: a solution is empty \
only when the table really prints "-" for it.
- Skip codes whose description is "Reserved" or that have no causes.
- "page" is the page where the code label is printed.
"""

CONCEPT_SYSTEM = """\
You give each elevator controller fault code a controller-neutral fault name (a "concept"), so \
that the same fault on controllers from different makers can share one diagnostic tree.

Rules:
- The concept names the fault as a technician sees it, not its cause, in short plain English \
(for example "Door lock circuit opens while running", "Overcurrent during acceleration", \
"Encoder signal fault"). No maker names, code numbers or parameter numbers.
- Codes that need essentially the same investigation share one concept; codes that need \
different investigation get different concepts.
- If an existing concept (from other controllers) means the same fault, reuse its concept_id and \
name exactly.
- concept_id: lowercase words joined by hyphens, from the concept name.
- category: the system the fault belongs to.
"""

EXTRACT_SCHEMA = {
    "type": "object",
    "properties": {"codes": {"type": "array", "items": {
        "type": "object",
        "properties": {
            "code": {"type": "string"},
            "description": {"type": "string"},
            "level": {"type": "string"},
            "page": {"type": "integer"},
            "causes": {"type": "array", "items": {
                "type": "object",
                "properties": {"subcode": {"type": "string"}, "cause": {"type": "string"},
                               "solution": {"type": "string"}},
                "required": ["subcode", "cause", "solution"],
                "additionalProperties": False,
            }},
        },
        "required": ["code", "description", "level", "page", "causes"],
        "additionalProperties": False,
    }}},
    "required": ["codes"],
    "additionalProperties": False,
}

CONCEPT_SCHEMA = {
    "type": "object",
    "properties": {"faults": {"type": "array", "items": {
        "type": "object",
        "properties": {"code": {"type": "string"}, "concept_id": {"type": "string"},
                       "concept": {"type": "string"}, "category": {"type": "string", "enum": CATEGORIES}},
        "required": ["code", "concept_id", "concept", "category"],
        "additionalProperties": False,
    }}},
    "required": ["faults"],
    "additionalProperties": False,
}

# Generator manuals (version 3 plan, G7): controllers (DSE, ComAp, SmartGen, ...), engine ECMs and
# AVRs list alarms, shutdowns and faults, often by name ("Low Oil Pressure") instead of a number,
# and often without separate cause and solution columns. Chosen by the manual folder's
# equipment.json "module": "generator".
GEN_CATEGORIES = ["engine_start", "fuel", "air_exhaust", "cooling", "lubrication", "speed_governor",
                  "battery_charging", "sensor_input", "ecm_communication", "alternator_voltage",
                  "frequency", "excitation_avr", "load_current", "protection_breaker", "mains_ats",
                  "synchronising", "controller_config", "maintenance", "other"]

GEN_EXTRACT_SYSTEM = """\
You copy the alarm, shutdown and fault lists of generator manuals (generator controllers such as \
DSE, ComAp, SmartGen or Woodward, engine ECMs, AVRs and alternators) into data, exactly. The \
page text comes from a PDF with the table columns kept by spacing; wrapped lines of one cell are \
spread over several lines.

Rules:
- code: the alarm or fault code exactly as the controller or the manual shows it: a number or \
code ("E042", "SPN 100 FMI 1", "LED 3 flashing") or, when the manual only gives a name, the \
alarm name as displayed ("Low Oil Pressure", "Fail to Start").
- description: what the alarm means, copied from the manual. level: warning, electrical trip, \
shutdown, indication, ... as printed ("" when not printed).
- causes: each possible cause with the action / solution printed next to it. When the manual \
only describes the alarm (no separate causes), give one item with cause = the condition that \
triggers it as the manual says, and solution = the action the manual gives, or "".
- Copy the words exactly (English). Only join wrapped lines of the same cell. Keep values, \
parameter names and terminal names unchanged. Never summarise, translate, correct or add.
- subcode: "" unless the manual gives a subcode or a failure mode number for the code.
- Skip rows that are only headings or "Reserved".
- "page" is the page where the code or alarm name is printed.
"""

GEN_CONCEPT_SYSTEM = """\
You give each generator alarm or fault code a brand-neutral fault name (a "concept"), so that \
the same fault on generators, controllers and engines from different makers can share one \
diagnostic tree.

Rules:
- The concept names the fault as a technician sees it, not its cause, in short plain English \
(for example "Low oil pressure shutdown", "Engine fails to start", "Generator over voltage", \
"Charge alternator failure"). No maker names, code numbers or parameter numbers.
- Codes that need essentially the same investigation share one concept; codes that need \
different investigation get different concepts.
- If an existing concept (from other generator manuals) means the same fault, reuse its \
concept_id and name exactly.
- concept_id: lowercase words joined by hyphens, from the concept name.
- category: the system the fault belongs to.
"""

usage_total = {"input": 0, "output": 0}


def ask(client, model, system, text, schema):
    """One structured-output call; returns the parsed JSON."""
    with client.messages.stream(
        model=model, max_tokens=32000, system=system,
        output_config={"effort": "high", "format": {"type": "json_schema", "schema": schema}},
        messages=[{"role": "user", "content": text}],
    ) as stream:
        response = stream.get_final_message()
    usage_total["input"] += response.usage.input_tokens
    usage_total["output"] += response.usage.output_tokens
    if response.stop_reason != "end_turn":
        raise RuntimeError(f"AI stopped early ({response.stop_reason})")
    return json.loads(next(b.text for b in response.content if b.type == "text"))


def words(text):
    return set(re.findall(r"[a-z0-9]+", text.lower()))


def extract_chunk(client, model, pages, first, last, system=EXTRACT_SYSTEM):
    """Codes whose label is printed on pages first..last (neighbour pages for rows that run over)."""
    parts = []
    for n in range(max(first - 1, 1), min(last + 1, len(pages)) + 1):
        role = "extract from this page" if first <= n <= last else "context only, do not extract"
        parts.append(f"===== PAGE {n} ({role}) =====\n{pages[n - 1]}")
    text = (f"Extract every fault code whose code label is printed on pages {first} to {last}. "
            "The neighbouring pages are only there to finish rows that run over a page break.\n\n"
            + "\n\n".join(parts))
    codes = ask(client, model, system, text, EXTRACT_SCHEMA)["codes"]
    # Check the copy: every word of a cause or solution should be on these pages.
    source = words("\n".join(parts))
    for c in codes:
        c["warnings"] = []
        if knowledge.normalize_code(c["code"]).lower() not in {
                knowledge.normalize_code(w).lower() for w in re.findall(r"\b[A-Za-z]*\d+\b", "\n".join(parts))}:
            c["warnings"].append("code not found on the pages")
        for item in c["causes"]:
            got = words(item["cause"] + " " + item["solution"])
            missing = got - source
            if got and len(missing) / len(got) > 0.1:
                c["warnings"].append(f"words not in the manual: {', '.join(sorted(missing)[:8])}")
            if not item["solution"].strip():
                c["warnings"].append(f"no solution for subcode {item['subcode'] or '-'}")
    return codes


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("manual_json", help="the <name>.manual.json made by prepare_manual.py")
    parser.add_argument("--pages", required=True, help="pages of the fault table, e.g. 184-203")
    parser.add_argument("--model", default="claude-haiku-5-5")
    parser.add_argument("--force", action="store_true", help="replace an existing list")
    args = parser.parse_args()

    manual_path = Path(args.manual_json)
    out_path = manual_path.with_name(manual_path.name.replace(".manual.json", ".faults.json"))
    if out_path.exists() and not args.force:
        sys.exit(f"{out_path} already exists (it may have been checked). Add --force to replace it.")
    manual = json.loads(manual_path.read_text(encoding="utf-8"))
    pages = manual["pages"]
    first, last = (int(x) for x in args.pages.split("-"))
    equipment_id = manual_path.parent.name
    meta_file = manual_path.parent / "equipment.json"
    module = (json.loads(meta_file.read_text(encoding="utf-8")).get("module", "lift")
              if meta_file.exists() else "lift")
    generator = module == "generator"
    extract_system = GEN_EXTRACT_SYSTEM if generator else EXTRACT_SYSTEM
    concept_system = GEN_CONCEPT_SYSTEM if generator else CONCEPT_SYSTEM
    concept_schema = CONCEPT_SCHEMA
    if generator:
        concept_schema = json.loads(json.dumps(CONCEPT_SCHEMA))
        concept_schema["properties"]["faults"]["items"]["properties"]["category"]["enum"] = GEN_CATEGORIES
    client = anthropic.Anthropic()
    started = time.time()

    # 1. Copy the table, a few pages per call, in parallel.
    chunks = [(a, min(a + CHUNK - 1, last)) for a in range(first, last + 1, CHUNK)]
    print(f"Reading pages {first}-{last} in {len(chunks)} parts...")
    with concurrent.futures.ThreadPoolExecutor(max_workers=5) as pool:
        results = list(pool.map(lambda ch: extract_chunk(client, args.model, pages, *ch, extract_system),
                                chunks))
    by_code = {}
    for codes in results:
        for c in codes:
            key = knowledge.normalize_code(c["code"])
            old = by_code.get(key)
            # A row split over two parts can come back twice: keep the fuller copy.
            if not old or len(json.dumps(c["causes"])) > len(json.dumps(old["causes"])):
                by_code[key] = c
    codes = sorted(by_code.values(), key=lambda c: (c["page"], knowledge.normalize_code(c["code"])))
    print(f"Found {len(codes)} fault codes.")

    # 2. Shared fault names, reusing those of other controllers.
    existing = {cid: e for cid, e in knowledge.concepts(module).items()
                if any(eq != equipment_id for eq, _ in e["codes"])}
    listing = "\n".join(f"{c['code']}: {c['description']} | causes: "
                        + "; ".join(i["cause"] for i in c["causes"])[:400] for c in codes)
    known = "\n".join(f"{cid}: {e['concept']} ({e['category']})" for cid, e in existing.items())
    text = ("Existing concepts from other controllers:\n" + (known or "(none yet)")
            + f"\n\nFault codes of {equipment_id}:\n{listing}")
    names = {knowledge.normalize_code(f["code"]): f
             for f in ask(client, args.model, concept_system, text, concept_schema)["faults"]}
    for c in codes:
        f = names.get(knowledge.normalize_code(c["code"]))
        if f:
            c.update(concept_id=f["concept_id"], concept=f["concept"], category=f["category"])
        else:
            c.update(concept_id="", concept="", category="other")
            c["warnings"].append("no fault name given")

    out = {
        "manual": manual["file"], "equipment_id": equipment_id, "pages": [first, last],
        "model": args.model, "made_at": time.strftime("%Y-%m-%d"),
        "checked": "",  # who checked the list against the manual, and when
        "codes": codes,
    }
    out_path.write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")

    flagged = [c for c in codes if c["warnings"]]
    cost = (usage_total["input"] * 0.10 + usage_total["output"] * 0.50) / 1e6 * 100
    print(f"Wrote {out_path} in {time.time() - started:.0f} s "
          f"(about {cost:.1f} US cents with Haiku).")
    print(f"{len(set(c['concept_id'] for c in codes))} fault names. "
          f"{len(flagged)} codes need a closer look:")
    for c in flagged:
        print(f"  {c['code']} (page {c['page']}): {'; '.join(c['warnings'])}")


if __name__ == "__main__":
    main()
