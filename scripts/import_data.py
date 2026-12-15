"""Merge a client's "Export data" zip into this computer's MAD AI database.

Usage (from the mad-ai folder, with the app stopped or running):
    .venv/bin/python scripts/import_data.py ~/Downloads/mad-ai-export.zip

Adds their cases, problem trees, experience, knowledge, generator records, service log, missing
information, new checking methods and reviews (app/merge.py explains the rules). This database is
copied to data/backups/ first. Merging the same zip twice changes nothing. The admin page has the
same as a button ("Import data").
"""

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app import db, merge  # noqa: E402


def main():
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    db.init()
    counts = merge.merge_file(sys.argv[1])
    done = ", ".join(f"{v} {k}" for k, v in counts.items() if v)
    print(f"Merged: {done}" if done else "Nothing new to merge (this export was merged before).")
    print("A copy of the database from before the merge is in data/backups/.")


if __name__ == "__main__":
    main()
