"""Draft the component knowledge records of a module (version 3 plan, G6).

Why: the client's generator specification calls component knowledge "the most important
development task": for every component how it works, how it fails, a basic test with ordinary
tools, an expert test with instruments, what the results mean and the safety rules. The AI drafts
these as general engineering knowledge (no model-specific values: those come from the manuals);
every record starts as "needs review" and a person approves it on the admin page
(/admin/components).

Usage:
    python scripts/draft_components.py generator              # draft every missing record
    python scripts/draft_components.py generator --only fuel  # one system
    python scripts/draft_components.py generator --force      # draft again (replaces the files)

Reads  modules/<module>/component_list.json  (the components, by system; edit freely)
Writes modules/<module>/components/<system>.json (one file per system; edit freely: an edited
record goes back to "needs review"). Costs roughly 2-4 US dollars for the whole generator list
with the default model; one system costs a few cents to a few tens of cents.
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

SYSTEM = """\
You write the component knowledge records of MAD AI, an assistant that teaches field technicians \
how to diagnose and repair {what}. The diagnosis AI reads these records while it guides a \
technician one step at a time, so they must be correct, practical and safe.

For each component you are given, write one record in short, plain English:
- name: the component name as given; aliases: other names technicians and manuals use for it \
(abbreviations included), [] if none.
- function: what it does, one or two sentences. how_it_works: the working principle, what it \
needs (supply, signal, pressure, drive), what controls it, what depends on it.
- failure_modes: how it typically fails (wear, blockage, leak, open or short circuit, ...). \
symptoms: what the technician notices when it fails. Also say in not_the_part how to tell this \
component's failure from a problem elsewhere (supply, wiring, a connected part, settings).
- basic_test: a practical first check with ordinary tools (looking, listening, hand operation, \
spanner, screwdriver, pliers, hand primer, a basic multimeter where suitable): tools, numbered \
steps (each one action), pass (what a good result looks like), fail_means (what a bad result \
means and what to check next). If there is no safe and valid basic test, say so in steps and \
leave tools [].
- expert_test: the professional test with instruments (multimeter, clamp meter, insulation \
tester, pressure gauge, oscilloscope, diagnostic software, test bench, compression tester, \
power quality analyser, load bank, ...): instruments, steps, pass, fail_means.
- applies_to: which engines or set-ups the record is for (for example "diesel, all injection \
types", "common rail only", "natural gas engines", "brushless alternators with PMG"), and what \
differs between them.
- safety: the specific hazards and precautions for working on or testing this component.

Rules:
- General engineering knowledge only. Never give a model-specific number (pressures, voltages, \
resistances, clearances, torques, intervals) as if it were universal: write "the manufacturer's \
value for this model" instead. Typical ranges only where they are truly generic and clearly \
marked "typical".
- Never suggest bypassing or disabling a protection, shutdown, interlock or filter; never \
loosening high-pressure fuel lines on a cranking or running engine; never testing gas leaks with \
a flame; never live electrical work without saying the precautions. Electrical tests on \
windings and insulation: set stopped, isolated, locked out, battery disconnected.
- A test result never proves a part bad on its own when supply, wiring or another part could \
cause the same result: say what to rule out first.
- Keep every step short and doable in the field.
"""

STEP_LIST = {"type": "array", "items": {"type": "string"}}
TEST = {"type": "object",
        "properties": {"tools": STEP_LIST, "steps": STEP_LIST, "pass": {"type": "string"},
                       "fail_means": {"type": "string"}},
        "required": ["tools", "steps", "pass", "fail_means"], "additionalProperties": False}
RECORD = {"type": "object",
          "properties": {"name": {"type": "string"}, "aliases": STEP_LIST,
                         "function": {"type": "string"}, "how_it_works": {"type": "string"},
                         "failure_modes": STEP_LIST, "symptoms": STEP_LIST,
                         "not_the_part": {"type": "string"},
                         "basic_test": TEST, "expert_test": TEST,
                         "applies_to": {"type": "string"}, "safety": STEP_LIST},
          "required": ["name", "aliases", "function", "how_it_works", "failure_modes", "symptoms",
                       "not_the_part", "basic_test", "expert_test", "applies_to", "safety"],
          "additionalProperties": False}
SCHEMA = {"type": "object", "properties": {"records": {"type": "array", "items": RECORD}},
          "required": ["records"], "additionalProperties": False}
WHAT = {"generator": "generator sets (diesel, petrol, natural gas and HFO engines, alternators, "
                     "AVRs, controllers, ATS, breakers and distribution)"}
BATCH = 8  # components per AI call (long answers: keep each call well inside the output limit)


def slug(text):
    return "-".join(re.findall(r"[a-z0-9]+", text.lower()))[:60]


def draft(client, model, module, title, names):
    """Records for the given component names, in the same order."""
    prompt = (f"System: {title}\nWrite one record for each of these components, in this order:\n"
              + "\n".join(f"- {n}" for n in names))
    # Streaming: a long answer would pass the SDK's 10-minute limit for a plain request.
    with client.messages.stream(
        model=model, max_tokens=32000, system=SYSTEM.format(what=WHAT.get(module, module)),
        output_config={"effort": "medium", "format": {"type": "json_schema", "schema": SCHEMA}},
        messages=[{"role": "user", "content": prompt}],
    ) as stream:
        response = stream.get_final_message()
    if response.stop_reason in ("max_tokens", "refusal"):
        raise RuntimeError(f"stopped: {response.stop_reason}")
    text = next(b.text for b in response.content if b.type == "text")
    return json.loads(text)["records"], response.usage


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("module")
    parser.add_argument("--only", nargs="*", help="systems to draft (keys in component_list.json)")
    parser.add_argument("--force", action="store_true", help="draft existing records again")
    parser.add_argument("--model", default="claude-sonnet-5-5")
    args = parser.parse_args()

    folder = ROOT / "modules" / args.module
    systems = json.loads((folder / "component_list.json").read_text(encoding="utf-8"))["systems"]
    out_dir = folder / "components"
    out_dir.mkdir(exist_ok=True)
    client = anthropic.Anthropic()
    total_in = total_out = 0
    started = time.time()
    for key, spec in systems.items():
        if args.only and key not in args.only:
            continue
        path = out_dir / f"{key}.json"
        data = json.loads(path.read_text(encoding="utf-8")) if path.exists() and not args.force else \
            {"system": key, "title": spec["title"], "records": []}
        have = {r["name"].lower() for r in data["records"]}
        todo = [n for n in spec["components"] if n.lower() not in have]
        if not todo:
            print(f"{key}: all {len(spec['components'])} records exist")
            continue
        for i in range(0, len(todo), BATCH):
            names = todo[i:i + BATCH]
            print(f"{key}: drafting {', '.join(names)} ...", flush=True)
            records, usage = draft(client, args.model, args.module, spec["title"], names)
            total_in += usage.input_tokens
            total_out += usage.output_tokens
            for r in records:
                r["id"] = f"{key}/{slug(r['name'])}"
                r["system"] = key
                r["source"] = f"AI draft ({args.model}), general engineering knowledge"
                data["records"].append(r)
            # Save after every call: a later error does not lose the records drafted so far.
            path.write_text(json.dumps(data, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    price = {"claude-sonnet-5-5": (2.0, 10.0), "claude-haiku-5-5": (0.10, 0.50), "claude-opus-5-5": (4.0, 20.0)}
    cost = sum(a * b for a, b in zip((total_in, total_out), price.get(args.model, (0, 0)))) / 1e6
    print(f"Done in {time.time() - started:.0f} s: {total_in} input and {total_out} output tokens "
          f"(about {cost:.2f} US dollars). "
          "Every new record is 'needs review' until approved on /admin/components.")


if __name__ == "__main__":
    main()
