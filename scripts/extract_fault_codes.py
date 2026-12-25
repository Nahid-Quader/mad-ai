"""Make the fault code list of a manual: every code with its causes and solutions, plus a
controller-neutral fault name (concept) so the same fault on different controllers shares one
problem tree.

Why: the app needs to know a controller's fault codes as data (to find the saved tree for a code,
and later to compare controllers). The manual's fault table is read once by the AI and saved;
a person then checks the list (the admin page shows it: /admin/faults).

Usage (once per manual, after prepare_manual.py; give the pages of the fault table):
    .venv/bin/python scripts/extract_fault_codes.py manuals/smile3000/Smile3000-User-Manual-EN.manual.json --pages 184-203

Writes <name>.faults.json next to the manual. Costs a few US cents with Haiku. Restart the app
afterwards. Add --force to make the list again (a checked list is then replaced: check again).
"""

import argparse
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app import documents, extraction, modules  # noqa: E402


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
    module = (json.loads(meta_file.read_text(encoding="utf-8")).get("module", modules.DEFAULT)
              if meta_file.exists() else modules.DEFAULT)
    started, meter = time.time(), extraction.Meter()
    tables = [{"first": first, "last": last, "codes": True}]

    print(f"Reading pages {first}-{last}...")
    borders = documents.with_borders(manual_path.with_name(manual["file"]), range(first - 1, last + 2))
    codes = extraction.fault_codes(pages, tables, module, args.model, meter=meter, borders=borders)
    print(f"Found {len(codes)} fault codes.")
    extraction.name_faults(codes, equipment_id, module, args.model, meter)

    out = {
        "manual": manual["file"], "equipment_id": equipment_id, "pages": [first, last],
        "model": args.model, "made_at": time.strftime("%Y-%m-%d"),
        "checked": "",  # who checked the list against the manual, and when
        "codes": codes,
    }
    out_path.write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")

    flagged = [c for c in codes if c["warnings"]]
    print(f"Wrote {out_path} in {time.time() - started:.0f} s "
          f"(about {meter.cents:.1f} US cents).")
    print(f"{len(set(c['concept_id'] for c in codes))} fault names. "
          f"{len(flagged)} codes need a closer look:")
    for c in flagged:
        print(f"  {c['code']} (page {c['page']}): {'; '.join(c['warnings'])}")


if __name__ == "__main__":
    main()
