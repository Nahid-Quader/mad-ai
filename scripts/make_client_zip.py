"""Build the zip to send to a client: the app, the manuals and a ready .env with their API key.

Usage (from the mad-ai folder):   .venv/bin/python scripts/make_client_zip.py
It asks for the client's Anthropic API key (typing is hidden) and writes
../mad-ai-client.zip. The Bangla how-to guide (docs/client-guide) is put at the top of the folder
as HOW_TO_USE.html, next to START_DEMO.bat, so the client sees it first. The client unzips it and double-clicks START_DEMO: nothing else to fill in
(the first admin account is made on their laptop at the first start).

The zip contains a secret API key: send it privately (not in a public group), and give the
client a key with an expiry date and a spend limit.
"""

import getpass
import re
import sys
import time
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT.parent / "mad-ai-client.zip"
# Never shipped: your own settings and data, installed packages, test results.
SKIP_DIRS = {".venv", "venv", "data", "tools", "__pycache__", ".git"}
SKIP_PATHS = {".env", "tests", "docs", "android", "scripts/build_apk.py",
              # developer files: the client only needs START_DEMO.bat and HOW_TO_USE.html on top
              "CLAUDE.md", "START_HERE.md", "README.md", ".gitignore"}


def wanted(path):
    rel = path.relative_to(ROOT).as_posix()
    if any(part in SKIP_DIRS for part in path.relative_to(ROOT).parts):
        return False
    return not any(rel == s or rel.startswith(s + "/") for s in SKIP_PATHS)


def main():
    key = getpass.getpass("Client's Anthropic API key (hidden, then Enter): ").strip()
    if not key.startswith("sk-ant-"):
        sys.exit("That does not look like a Anthropic API key (it starts with sk-ant-). Nothing written.")
    env = (ROOT / ".env.example").read_text(encoding="utf-8")
    env = re.sub(r"(?m)^ANTHROPIC_API_KEY=.*$", f"ANTHROPIC_API_KEY={key}", env)
    env = re.sub(r"(?m)^MOCK_AI=.*$", "MOCK_AI=0", env)
    # The data stays outside the program folder: a new version in a new folder finds it again.
    env += ("\n# All cases, photos and accounts. Do not delete this folder.\nDATA_DIR=~/MAD AI data\n")
    # Optional: the client's computer joins our Tailscale account by itself (no sign-in there).
    ts_key = getpass.getpass("Tailscale auth key for the client's computer (hidden; Enter = the client "
                             "signs in himself): ").strip()
    if ts_key:
        if not ts_key.startswith("tskey-"):
            sys.exit("That does not look like a Tailscale auth key (it starts with tskey-). Nothing written.")
        name = input("Name for the client's computer in the link [mad-ai-client]: ").strip() or "mad-ai-client"
        env = re.sub(r"(?m)^TAILSCALE_AUTHKEY=.*$", f"TAILSCALE_AUTHKEY={ts_key}", env)
        env = re.sub(r"(?m)^TAILSCALE_NAME=.*$", f"TAILSCALE_NAME={name}", env)

    files = sorted(p for p in ROOT.rglob("*") if p.is_file() and wanted(p))
    with zipfile.ZipFile(OUT, "w", zipfile.ZIP_DEFLATED) as z:
        for p in files:
            z.write(p, "mad-ai/" + p.relative_to(ROOT).as_posix())
        z.writestr("mad-ai/.env", env)
        # A new number = a new version: the first start makes a backup (scripts/old_version.py).
        z.writestr("mad-ai/version.txt", time.strftime("%Y-%m-%d %H:%M:%S"))
        # The client's guide, first thing they see (plain English file name: Windows shows it right).
        z.write(ROOT / "docs" / "client-guide" / "index.html", "mad-ai/HOW_TO_USE.html")
    size = OUT.stat().st_size / 1_000_000
    print(f"Done: {OUT} ({len(files) + 1} files, {size:.0f} MB).")
    print("It contains the client's API key" + (" and a Tailscale auth key" if ts_key else "")
          + ": send it privately.")


if __name__ == "__main__":
    main()
