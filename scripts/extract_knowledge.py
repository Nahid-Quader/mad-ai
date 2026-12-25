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
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app import extraction, knowledge  # noqa: E402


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
    started, meter = time.time(), extraction.Meter()
    module = knowledge.equipment_module(manual_path.parent.name)

    codes = faults["codes"]
    extraction.sort_causes(codes, module, args.model, meter)
    rows, parts = extraction.knowledge_rows(codes)
    tables = [{"first": faults["pages"][0], "last": faults["pages"][1]}]
    aliases = extraction.same_names(parts, manual["pages"], tables, module, args.model, meter)

    out = {
        "manual": manual["file"], "equipment_id": manual_path.parent.name, "model": args.model,
        "made_at": time.strftime("%Y-%m-%d"),
        "checked": "",  # who checked the parts and names against the manual, and when
        "rows": rows,
        "parts": parts,
        "aliases": aliases,
    }
    out_path.write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"Wrote {out_path} in {time.time() - started:.0f} s (about {meter.cents:.1f} US cents): "
          f"{len(rows)} problem rows, {len(parts)} parts, {len(aliases)} name groups.")


if __name__ == "__main__":
    main()
