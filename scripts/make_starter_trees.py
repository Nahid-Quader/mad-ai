"""Make starter problem trees for common problems of a module (a test of the plan's idea).

Why: today the first case of a problem builds its tree and every later case starts from it, so a
weak first tree is repeated. A starter tree, made once from the component records and checked by
a person, gives every case of that problem a good, equal start from the first day. The app loads
it (knowledge.load_starter_trees) only for problems that have no tree yet.

Usage:
    python scripts/make_starter_trees.py generator --cases tests/starter_tree_cases.json
    (each case's "starter" is the problem name; existing files are kept, --force remakes them)
    python scripts/make_starter_trees.py lift --equipment smile3000 --codes E42 E41 E53
    (fault codes: built from that manual's fault entry first; one tree per shared fault name,
    used by every controller whose code means the same fault)

Writes modules/<module>/trees/<slug>.json. Costs a few US cents per tree (stronger model).
"""

import argparse
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import anthropic  # noqa: E402

from app import config, knowledge  # noqa: E402,F401  (config loads .env for the API key)

SYSTEM = """\
You write the starter problem tree for one common problem of a {what}. Every case of this \
problem will start from your tree: the diagnosis AI then asks a field technician one question at \
a time and prunes the tree with evidence. A person checks the tree before it is used.

The tree:
- 5 to 8 main causes, ordered by how likely they are in the field AND how quick and safe they are \
to check (a cheap, common check first). Add sub-causes (parent = the main cause's id) only where a \
main cause clearly splits into separately checkable parts.
- Each cause: id ("c1", "c2", ...), parent ("" for a main cause), cause (short English, \
brand-neutral: no parameter numbers, terminal names or code numbers), source "general", check \
(the test or observation that confirms or rules it out, short English).
- Think across systems: a symptom in one system often comes from another (low voltage from low \
speed, a shutdown from a sensor or its wiring rather than the engine).
- General engineering knowledge only; never a model-specific value.

The opening questions:
- 2 to 5 general first questions that every case of this problem needs, in the order to ask \
them, written in simple Bangla in Bangla script (বাংলা অক্ষরে; never romanised Bangla such as \
"ache ki"), with technical terms, part names and units in English. One question \
or one test each, at most about 25 words, no explanation. Prefer Yes/No and numbers.
- Never two questions in one (no "X আছে এবং Y দেখায় কি?", no two question marks): the app shows \
Yes / No buttons, and "No" must have one clear meaning. A number question asks for one value. \
Use text only when the answer really is a word or a message (then ask a Yes/No first if you can).
- answer_type: yes_no, number (give unit; min and max only when generic), text, photo, test (a \
component test with its PASS condition in the question), or done. call_if: always, if_yes, \
if_no or if_outside. why: one short Bangla line. cause_ids: the causes the question is about.
- Safety inside the question when it needs it (engine stopped, battery disconnected, insulated \
probes). Never a check that touches live terminals, loosens high-pressure fuel lines on a running \
engine or bypasses a protection.
"""

ASK = {"type": "object",
       "properties": {"text": {"type": "string"},
                      "answer_type": {"type": "string", "enum": ["yes_no", "number", "text", "photo", "test", "done"]},
                      "unit": {"type": "string"}, "min": {"type": "string"}, "max": {"type": "string"},
                      "call_if": {"type": "string", "enum": ["always", "if_yes", "if_no", "if_outside"]},
                      "why": {"type": "string"}, "cause_ids": {"type": "array", "items": {"type": "string"}}},
       "required": ["text", "answer_type", "unit", "min", "max", "call_if", "why", "cause_ids"],
       "additionalProperties": False}
SCHEMA = {"type": "object",
          "properties": {
              "causes": {"type": "array", "items": {
                  "type": "object",
                  "properties": {"id": {"type": "string"}, "parent": {"type": "string"},
                                 "cause": {"type": "string"}, "source": {"type": "string"},
                                 "check": {"type": "string"}},
                  "required": ["id", "parent", "cause", "source", "check"], "additionalProperties": False}},
              "opening": {"type": "array", "items": ASK}},
          "required": ["causes", "opening"], "additionalProperties": False}
MANUAL_RULES = """
This tree is for a fault CODE. The controller manual's own entry for it is given (meaning, causes,
solutions, page): build the tree from those causes first (source "this_manual"), then add the
real-world causes the manual does not list (loose or damaged wiring and connectors, dirt, wear,
water, misadjustment, supply problems, recent work; source "general"). The tree is shared by every
controller whose code means this same fault, so write causes and checks controller-neutral: no
parameter numbers, terminal names or fault code numbers. Write opening questions for the fault in
general on any lift ("one landing", not "floor 5"); a question about the fault's subcode in the
fault log is fine, but never name the fault code itself (other controllers use other codes).
Prefer checks with power off and locked out; a measurement on a powered or running lift only when
nothing else can show it, and then say insulated probes and hands clear in the question.
"""
WHAT = {"lift": "lift (elevator) and its controller, drive, doors and safety circuit",
        "generator": "generator set (diesel, petrol, gas or HFO engine, alternator with AVR, controller, "
                     "ATS and breakers)"}


def slug(text):
    return "-".join(re.findall(r"[a-z0-9]+", text.lower()))[:60]


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("module")
    parser.add_argument("--cases", help="a test case file whose cases name a 'starter' problem")
    parser.add_argument("--codes", nargs="*", help="fault codes of --equipment's manual (one tree per shared fault)")
    parser.add_argument("--equipment", help="the equipment folder whose fault list the codes come from")
    parser.add_argument("--model", default="claude-sonnet-5-5")
    parser.add_argument("--force", action="store_true")
    args = parser.parse_args()

    jobs = []  # (problem name, concept id without the module, manual entry or None)
    if args.cases:
        for c in json.loads(Path(args.cases).read_text(encoding="utf-8")):
            if c.get("starter") and c.get("module", "lift") == args.module:
                jobs.append((c["starter"], f"p-{slug(c['starter'])}", None))
    for code in args.codes or []:
        entry = knowledge.find_fault(args.equipment, code)
        if not entry or not entry.get("concept_id"):
            sys.exit(f"{code}: not in the fault list of {args.equipment}")
        cid = entry["concept_id"].split(":", 1)[-1]
        jobs.append((entry["concept"], cid, entry))
    jobs = list({cid: (name, cid, entry) for name, cid, entry in jobs}.values())  # one per shared fault
    out_dir = ROOT / "modules" / args.module / "trees"
    out_dir.mkdir(exist_ok=True)
    client = anthropic.Anthropic()
    tokens = [0, 0]
    for name, concept, entry in jobs:
        path = out_dir / f"{slug(concept)}.json"
        if path.exists() and not args.force:
            print(f"= {name}: exists")
            continue
        # The component records about this problem, as background (general knowledge).
        hits = knowledge.search_knowledge(name, module=args.module, limit=8)
        prompt = (f"Problem: {name}\n\nRelated component records (general knowledge, use as ideas):\n"
                  + "\n".join(f"- {h[:900]}" for h in hits))
        system = SYSTEM.format(what=WHAT.get(args.module, args.module))
        if entry:  # a fault code: the manual's own entry comes first
            prompt = (f"Fault: {entry['code']} \"{entry['description']}\" (shared fault name: {name}), "
                      f"from the manual page {entry['page']}. Causes and solutions in the manual:\n"
                      + "\n".join(f"- {('subcode ' + c['subcode'] + ': ') if c['subcode'] else ''}"
                                   f"{c['cause']} | {c['solution']}" for c in entry["causes"])
                      + "\n\nOther knowledge (ideas only):\n" + "\n".join(f"- {h[:600]}" for h in hits))
            system += MANUAL_RULES
        with client.messages.stream(
            model=args.model, max_tokens=16000, system=system,
            output_config={"effort": "medium", "format": {"type": "json_schema", "schema": SCHEMA}},
            messages=[{"role": "user", "content": prompt}],
        ) as stream:
            response = stream.get_final_message()
        if response.stop_reason in ("max_tokens", "refusal"):
            sys.exit(f"{name}: stopped ({response.stop_reason})")
        tree = json.loads(next(b.text for b in response.content if b.type == "text"))
        tokens[0] += response.usage.input_tokens
        tokens[1] += response.usage.output_tokens
        path.write_text(json.dumps({
            "problem_name": name, "concept": concept, "lang": "bn",
            "equipment_id": args.equipment or f"{args.module}-any",
            "source": (f"starter tree ({args.model}) from {args.equipment} {entry['code']}, manual page "
                       f"{entry['page']}; needs review" if entry else f"starter tree ({args.model}), needs review"),
            "causes": tree["causes"], "opening": tree["opening"]}, ensure_ascii=False, indent=1) + "\n",
            encoding="utf-8")
        print(f"+ {name}: {len(tree['causes'])} causes, {len(tree['opening'])} opening questions")
    cost = (tokens[0] * 2 + tokens[1] * 10) / 1e6 if "sonnet" in args.model else 0
    print(f"Done: {tokens[0]} in, {tokens[1]} out tokens" + (f" (about {cost:.2f} US dollars)" if cost else ""))


if __name__ == "__main__":
    main()
