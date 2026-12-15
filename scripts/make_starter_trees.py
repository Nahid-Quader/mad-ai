"""Make starter problem trees for common problems of a module (a test of the plan's idea).

Why: today the first case of a problem builds its tree and every later case starts from it, so a
weak first tree is repeated. A starter tree, made once from the component records and checked by
a person, gives every case of that problem a good, equal start from the first day. The app loads
it (knowledge.load_starter_trees) only for problems that have no tree yet.

Usage:
    python scripts/make_starter_trees.py generator --cases tests/starter_tree_cases.json
    (each case's "starter" is the problem name; existing files are kept, --force remakes them)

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
them, written in simple Bangla (technical terms, part names and units in English). One question \
or one test each, at most about 25 words, no explanation. Prefer Yes/No and numbers.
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
WHAT = {"generator": "generator set (diesel, petrol, gas or HFO engine, alternator with AVR, controller, "
                     "ATS and breakers)"}


def slug(text):
    return "-".join(re.findall(r"[a-z0-9]+", text.lower()))[:60]


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("module")
    parser.add_argument("--cases", required=True, help="a test case file whose cases name a 'starter' problem")
    parser.add_argument("--model", default="claude-sonnet-5-5")
    parser.add_argument("--force", action="store_true")
    args = parser.parse_args()

    names = list(dict.fromkeys(c["starter"] for c in json.loads(Path(args.cases).read_text(encoding="utf-8"))
                               if c.get("starter") and c.get("module", "lift") == args.module))
    out_dir = ROOT / "modules" / args.module / "trees"
    out_dir.mkdir(exist_ok=True)
    client = anthropic.Anthropic()
    tokens = [0, 0]
    for name in names:
        path = out_dir / f"{slug(name)}.json"
        if path.exists() and not args.force:
            print(f"= {name}: exists")
            continue
        # The component records about this problem, as background (general knowledge).
        hits = knowledge.search_knowledge(name, module=args.module, limit=8)
        prompt = (f"Problem: {name}\n\nRelated component records (general knowledge, use as ideas):\n"
                  + "\n".join(f"- {h[:900]}" for h in hits))
        with client.messages.stream(
            model=args.model, max_tokens=16000, system=SYSTEM.format(what=WHAT.get(args.module, args.module)),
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
            "problem_name": name, "concept": f"p-{slug(name)}", "lang": "bn",
            "equipment_id": f"{args.module}-any", "source": f"starter tree ({args.model}), needs review",
            "causes": tree["causes"], "opening": tree["opening"]}, ensure_ascii=False, indent=1) + "\n",
            encoding="utf-8")
        print(f"+ {name}: {len(tree['causes'])} causes, {len(tree['opening'])} opening questions")
    cost = (tokens[0] * 2 + tokens[1] * 10) / 1e6 if "sonnet" in args.model else 0
    print(f"Done: {tokens[0]} in, {tokens[1]} out tokens" + (f" (about {cost:.2f} US dollars)" if cost else ""))


if __name__ == "__main__":
    main()
