"""Copy a maintenance schedule from an engine manual into a schedule file (version 3 plan, M6).

Why: the due list of every generator needs the maker's own service intervals for its engine
(generator spec Part 29.8), and they must never be invented. The AI only copies the manual's
schedule table: every task, its interval exactly as printed ("Every 250 Service Hours or 6
Months", "Daily", "Every Week"), the operation (inspect, clean, replace, ...) and the page. A
person then compares it with the manual and approves it on /admin/maintenance.

Usage (after prepare_manual.py; give the pages of the schedule table):
    python scripts/extract_maintenance.py manuals/gen-engine-perkins-1100/<file>.manual.json \\
        --pages 52-53 --id perkins-1100 --title "Perkins 1100 series" \\
        --match engine_brand=perkins,engine_model=1104 --match engine_brand=perkins,engine_model=1106

Writes modules/<module>/maintenance/<id>.json (the module comes from the folder's
equipment.json). --policy marks a client's own policy (never shown as the maker's). Costs a few
US cents. Add --force to replace an existing schedule (it must then be reviewed again).
"""

import argparse
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import anthropic  # noqa: E402

from app import config  # noqa: E402,F401  (loads .env for the API key)
from app.maintenance import OPERATIONS  # noqa: E402

SYSTEM = """\
You copy the maintenance schedule (maintenance interval schedule) of an engine or generator \
manual into data, exactly. The page text comes from a PDF; tables keep their columns by spacing.

Rules:
- One task per line of the schedule, in the order printed: item (the part or system, as \
printed) and operation_text (the operation exactly as printed, e.g. "Inspect/Adjust/Replace", \
"Test/Change", "Drain"). A combined entry such as "Inspect/Adjust/Replace" stays ONE task: the \
later operations are done only when the first one finds it necessary.
- operation: the FIRST operation of operation_text, as one of: {ops} ("Inspect/Check" -> inspect \
or check, "Replace/Change" -> replace, "Clean" -> clean, "Drain" -> drain, "Adjust" -> adjust, \
"Test" -> test, "Lubricate/Grease" -> lubricate, other -> service). Inspection is never \
replacement: "Inspect/Replace" is operation inspect.
- interval_text: the interval heading or text exactly as printed for that task ("Every 500 \
Service Hours or 1 Year", "Daily", "When Required", "Every 250 Service Hours").
- hours, months, days: the numbers from that interval only: service hours, months (1 year = 12) \
and days (daily = 1, every week = 7); "" for what the interval does not give. "When required" \
and first-service-only intervals: all three "".
- materials: oil, coolant, filters, quantities or specifications printed next to the task ("" \
if none). procedure: a short note printed with it ("" if none). page: where it is printed.
- Copy, never invent: no interval, quantity or specification that is not printed. Skip headings, \
notes and safety boxes that are not tasks.
"""

SCHEMA = {
    "type": "object",
    "properties": {"tasks": {"type": "array", "items": {
        "type": "object",
        "properties": {"item": {"type": "string"},
                       "operation_text": {"type": "string"},
                       "operation": {"type": "string", "enum": list(OPERATIONS)},
                       "interval_text": {"type": "string"}, "hours": {"type": "string"},
                       "months": {"type": "string"}, "days": {"type": "string"},
                       "materials": {"type": "string"}, "procedure": {"type": "string"},
                       "page": {"type": "integer"}},
        "required": ["item", "operation_text", "operation", "interval_text", "hours", "months", "days", "materials",
                     "procedure", "page"],
        "additionalProperties": False}}},
    "required": ["tasks"],
    "additionalProperties": False,
}


def number(text):
    m = re.search(r"\d+(?:\.\d+)?", str(text or ""))
    return float(m.group()) if m else None


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("manual_json")
    parser.add_argument("--pages", required=True, help="pages of the schedule table, e.g. 52-53")
    parser.add_argument("--id", required=True, help="schedule id, e.g. perkins-1100")
    parser.add_argument("--title", required=True)
    parser.add_argument("--match", action="append", default=[],
                        help="record fields it fits, e.g. engine_brand=perkins,engine_model=1104 (repeatable)")
    parser.add_argument("--policy", action="store_true", help="a client's own policy, not the maker's")
    parser.add_argument("--model", default="claude-sonnet-5-5")
    parser.add_argument("--force", action="store_true")
    args = parser.parse_args()

    manual_path = Path(args.manual_json)
    meta = json.loads((manual_path.parent / "equipment.json").read_text(encoding="utf-8"))
    module = meta.get("module", "generator")
    out_dir = ROOT / "modules" / module / "maintenance"
    out = out_dir / f"{args.id}.json"
    if out.exists() and not args.force:
        sys.exit(f"{out} exists (it may have been approved). Add --force to replace it.")
    match = [dict(kv.split("=", 1) for kv in m.split(",") if "=" in kv) for m in args.match]
    if not match:
        sys.exit("Give at least one --match, e.g. --match engine_brand=perkins,engine_model=1104")

    manual = json.loads(manual_path.read_text(encoding="utf-8"))
    first, last = (int(x) for x in args.pages.split("-"))
    text = "\n\n".join(f"=== PAGE {p} ===\n{manual['pages'][p - 1]}" for p in range(first, last + 1))
    client = anthropic.Anthropic()
    with client.messages.stream(
        model=args.model, max_tokens=32000, system=SYSTEM.format(ops=", ".join(OPERATIONS)),
        output_config={"effort": "medium", "format": {"type": "json_schema", "schema": SCHEMA}},
        messages=[{"role": "user", "content": text}],
    ) as stream:
        response = stream.get_final_message()
    if response.stop_reason in ("max_tokens", "refusal"):
        sys.exit(f"stopped: {response.stop_reason}")
    tasks = json.loads(next(b.text for b in response.content if b.type == "text"))["tasks"]
    for t in tasks:
        for k in ("hours", "months", "days"):
            t[k] = number(t[k])
    out_dir.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps({
        "id": args.id, "title": args.title, "match": match, "policy": args.policy,
        "source": f"{manual['file']}, pages {first}-{last} ({meta.get('name', '')})",
        "tasks": tasks}, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    no_interval = [t["item"] for t in tasks if not (t["hours"] or t["months"] or t["days"])]
    print(f"Wrote {out}: {len(tasks)} tasks ({response.usage.input_tokens} in, "
          f"{response.usage.output_tokens} out tokens). NEEDS REVIEW on /admin/maintenance.")
    if no_interval:
        print(f"{len(no_interval)} tasks without a fixed interval (when required / first service): "
              + "; ".join(no_interval[:10]))


if __name__ == "__main__":
    main()
