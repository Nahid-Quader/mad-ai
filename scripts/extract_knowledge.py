"""Fill the client's knowledge tables from a manual's fault table: the Parts table, physical and
electrical problem rows, and names that mean the same thing (aliases).

Why: the client wants generic knowledge tables that grow with every manual (Module 1, "Knowledge
Database Tables"), and the same part has different names in different manuals ("MCB", "main
control board", "motherboard"). The cause and solution words are copied from the manual's fault
table (made by extract_fault_codes.py); the AI only names the part each cause is about, sorts it
into physical or electrical, and lists the aliases.

Usage (once per manual, after extract_fault_codes.py):
    .venv/bin/python scripts/extract_knowledge.py manuals/smile3000/Smile3000-User-Manual-EN.manual.json

Writes <name>.knowledge.json next to the manual (it ships with the manual). The app loads it into
the knowledge tables at start-up. Costs about 2 US cents with Haiku. Add --force to make it again.
"""

import argparse
import json
import re
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import anthropic  # noqa: E402

from app import config  # noqa: E402,F401  (loads .env for the API key)

CHUNK = 15  # fault codes per AI call

PARTS_SYSTEM = """\
You sort the causes from an elevator controller's fault table. For each cause, given by its \
number, say which part or component it is about and what kind of problem it is.

Rules:
- part: the physical part or component the cause is about, as a short general English name a \
technician would use, singular, with the manual's abbreviation in brackets when the manual uses \
one (for example "Door lock contactor", "Encoder", "Braking resistor", "Main control board \
(MCB)", "Hall door lock contact", "Input power supply"). Use the same name for the same part \
every time.
- kind: "electrical" (electrical, electronic or circuit: wiring, boards, contactors, sensors, \
supply, signals), "physical" (mechanical or physical: doors, rollers, ropes, brake mechanics, \
installation, dirt, wear), or "skip" (only a parameter setting, a software state or a reminder, \
no part to check).
- Answer for every number given, nothing else.
"""

ALIAS_SYSTEM = """\
You list names that mean the same thing in elevator work, so a search for one name also finds the \
others. You get part names and abbreviations from one controller's manual, each abbreviation with \
a line where the manual uses it.

Rules:
- Each group: the names for ONE thing: the abbreviation, its full name, and other names \
technicians commonly use for it (for example ["MCB", "main control board", "main board", \
"motherboard"], ["hall door", "landing door"], ["car door", "cabin door"]).
- Only give a full name for an abbreviation when the manual line shows it or it is the standard \
meaning in elevator work; skip abbreviations you are not sure about.
- Lower-case words except abbreviations. At least 2 names per group. No group for a single name.
"""

PARTS_SCHEMA = {
    "type": "object",
    "properties": {"items": {"type": "array", "items": {
        "type": "object",
        "properties": {"n": {"type": "integer"}, "part": {"type": "string"},
                       "kind": {"type": "string", "enum": ["electrical", "physical", "skip"]}},
        "required": ["n", "part", "kind"],
        "additionalProperties": False,
    }}},
    "required": ["items"],
    "additionalProperties": False,
}

ALIAS_SCHEMA = {
    "type": "object",
    "properties": {"groups": {"type": "array", "items": {"type": "array", "items": {"type": "string"}}}},
    "required": ["groups"],
    "additionalProperties": False,
}

usage_total = {"input": 0, "output": 0}


def ask(client, model, system, text, schema):
    with client.messages.stream(
        model=model, max_tokens=32000, system=system,
        output_config={"effort": "medium", "format": {"type": "json_schema", "schema": schema}},
        messages=[{"role": "user", "content": text}],
    ) as stream:
        response = stream.get_final_message()
    usage_total["input"] += response.usage.input_tokens
    usage_total["output"] += response.usage.output_tokens
    if response.stop_reason != "end_turn":
        raise RuntimeError(f"AI stopped early ({response.stop_reason})")
    return json.loads(next(b.text for b in response.content if b.type == "text"))


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("manual_json", help="the <name>.manual.json made by prepare_manual.py")
    parser.add_argument("--model", default="claude-haiku-5-5")
    parser.add_argument("--force", action="store_true", help="replace an existing file")
    args = parser.parse_args()

    manual_path = Path(args.manual_json)
    faults_path = manual_path.with_name(manual_path.name.replace(".manual.json", ".faults.json"))
    out_path = manual_path.with_name(manual_path.name.replace(".manual.json", ".knowledge.json"))
    if not faults_path.exists():
        sys.exit(f"{faults_path} is missing: run scripts/extract_fault_codes.py first.")
    if out_path.exists() and not args.force:
        sys.exit(f"{out_path} already exists (it may have been checked). Add --force to replace it.")
    manual = json.loads(manual_path.read_text(encoding="utf-8"))
    faults = json.loads(faults_path.read_text(encoding="utf-8"))
    client = anthropic.Anthropic()
    started = time.time()

    # 1. Each cause of the fault table: which part, physical or electrical (words stay the manual's).
    causes = [(code, item) for code in faults["codes"] for item in code["causes"]]
    sorted_items = {}
    for start in range(0, len(causes), CHUNK * 3):
        part = causes[start:start + CHUNK * 3]
        listing = "\n".join(f"{start + i + 1}. [{c['code']} {c['description']}] {it['cause']} | "
                            f"solution: {it['solution'][:200]}" for i, (c, it) in enumerate(part))
        for it in ask(client, args.model, PARTS_SYSTEM, listing, PARTS_SCHEMA)["items"]:
            sorted_items[it["n"]] = it
    rows, parts = [], {}
    for n, (code, item) in enumerate(causes, 1):
        it = sorted_items.get(n)
        if not it or it["kind"] == "skip" or not it["part"].strip():
            continue
        name = it["part"].strip()
        sub = f" (subcode {item['subcode']})" if item["subcode"] else ""
        rows.append({"kind": it["kind"], "subject": name,
                     "problem": f"{item['cause']} [{code['code']}{sub}: {code['description']}]",
                     "check_how": "", "solution": item["solution"], "codes": [code["code"]]})
        parts.setdefault(name, [])
        label = f"{code['code']} {code['description']}"
        if label not in parts[name]:
            parts[name].append(label)

    # 2. Names that mean the same thing: abbreviations of the fault table with a line of context.
    text = "\n".join(manual["pages"][faults["pages"][0] - 1:faults["pages"][1]])
    abbreviations = sorted(set(re.findall(r"\b[A-Z]{2,6}\b", text)) - {"NO", "NC", "OFF", "ON"})
    context = []
    for ab in abbreviations:
        line = next((" ".join(ln.split()) for p in manual["pages"] for ln in p.splitlines()
                     if re.search(rf"\b{ab}\b", ln)), "")
        context.append(f"{ab}: {line[:160]}")
    aliases = ask(client, args.model, ALIAS_SYSTEM,
                  "Part names:\n" + "\n".join(parts) + "\n\nAbbreviations with a manual line:\n"
                  + "\n".join(context), ALIAS_SCHEMA)["groups"]
    aliases = [g for g in ([n.strip() for n in grp if n.strip()] for grp in aliases) if len(g) >= 2]

    out = {
        "manual": manual["file"], "equipment_id": manual_path.parent.name, "model": args.model,
        "made_at": time.strftime("%Y-%m-%d"),
        "checked": "",  # who checked the parts and names against the manual, and when
        "rows": rows,
        "parts": [{"part": k, "faults": v} for k, v in sorted(parts.items())],
        "aliases": aliases,
    }
    out_path.write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    cost = (usage_total["input"] * 0.10 + usage_total["output"] * 0.50) / 1e6 * 100
    print(f"Wrote {out_path} in {time.time() - started:.0f} s (about {cost:.1f} US cents with Haiku): "
          f"{len(rows)} problem rows, {len(parts)} parts, {len(aliases)} name groups.")


if __name__ == "__main__":
    main()
