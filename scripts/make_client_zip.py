"""Build the zip to send to a client: the app, the manuals and a ready .env with their API key.

Usage (from the mad-ai folder):   python3 scripts/make_client_zip.py ["1.0 Beta 2"]
The version comes from the file VERSION and goes into the file name (../mad-ai-client_1.0-beta.1.zip), the
app and the guide. A version is made once: when something changed since its zip was made, the script asks for
a new one (normally the next beta: 1.0 Beta 2) and writes it into VERSION.
It then asks for the client's Anthropic API key (typing is hidden). The Bangla how-to guide (docs/client-guide) is put at the top of the folder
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
import zlib
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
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


def clean_version(text):
    """'1.0 beta2' or '1.0-beta.2' -> '1.0 Beta 2'; the official one is only '1.0'. None when it is not a version."""
    m = re.fullmatch(r"(\d+\.\d+(?:\.\d+)?)(?:[ _-]*beta[ ._-]*(\d+))?", text.strip(), re.I)
    return m[1] + (f" Beta {m[2]}" if m[2] else "") if m else None


def next_versions(version):
    """What can come after this version: [(version, what it is for)]."""
    number, _, beta = version.partition(" Beta ")
    if beta:
        return [(f"{number} Beta {int(beta) + 1}", "the next test version"), (number, "the official version, testing is finished")]
    first, second = number.split(".")[:2]
    return [(f"{first}.{int(second) + 1} Beta 1", "new features"), (f"{int(first) + 1}.0 Beta 1", "a big change")]


def file_version(version):
    """For file names and git tags: '1.0 Beta 1' -> '1.0-beta.1'."""
    return version.replace(" Beta ", "-beta.")


def zip_path(version):
    return ROOT.parent / f"mad-ai-client_{file_version(version)}.zip"


def changed_since(out, files):
    """Did a file of the package change since this zip was made? (Every zip keeps a checksum per file.)"""
    own = {"mad-ai/" + n for n in (".env", "version.txt", "VERSION", "HOW_TO_USE.html")}
    with zipfile.ZipFile(out) as z:
        before = {i.filename: i.CRC for i in z.infolist() if i.filename not in own}
        guide, version = (z.read(f"mad-ai/{n}").decode("utf-8") for n in ("HOW_TO_USE.html", "VERSION"))
    now = {"mad-ai/" + p.relative_to(ROOT).as_posix(): zlib.crc32(p.read_bytes()) for p in files}
    return guide != guide_text(version.strip()) or before != {n: c for n, c in now.items() if n not in own}


def guide_text(version):
    """The client's guide with the version filled in."""
    text = (ROOT / "docs" / "client-guide" / "index.html").read_text(encoding="utf-8")
    return text.replace("{VERSION}", version).replace("{FILE_VERSION}", file_version(version))


def choose_version(files, given=""):
    """The version of this package. Never two different packages with one version."""
    now = clean_version((ROOT / "VERSION").read_text(encoding="utf-8"))
    version = clean_version(given or now or "")
    while True:
        if not version:
            print("A version looks like 1.0 Beta 2, or 1.0 for the official one.")
        elif not zip_path(version).exists():
            return version
        elif not changed_since(zip_path(version), files):
            print(f"{zip_path(version).name} exists already and nothing changed since: it will be made again.")
            return version
        else:
            print(f"{zip_path(version).name} exists already and the app changed since then: a new version is needed.")
            now = version
        for v, why in next_versions(now or "1.0 Beta 0"):
            print(f"  {v}: {why}")
        version = clean_version(input("Type the new version: "))


def main():
    files = sorted(p for p in ROOT.rglob("*") if p.is_file() and wanted(p))
    version = choose_version(files, sys.argv[1] if len(sys.argv) > 1 else "")
    out = zip_path(version)
    print(f"Making {out.name}")
    news = ROOT / "app" / "whats_new.py"
    if news.exists() and f'"{version}": [' not in news.read_text(encoding="utf-8"):
        print(f"NOTE: app/whats_new.py has no list for {version}, so admins will not see what is new.")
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

    unfinished = out.with_name(out.name + ".part")  # a stopped run leaves no half zip with this name
    with zipfile.ZipFile(unfinished, "w", zipfile.ZIP_DEFLATED) as z:
        for p in files:
            if p != ROOT / "VERSION":
                z.write(p, "mad-ai/" + p.relative_to(ROOT).as_posix())
        z.writestr("mad-ai/VERSION", version + "\n")
        z.writestr("mad-ai/.env", env)
        # A new number = a new version: the first start makes a backup (scripts/old_version.py).
        z.writestr("mad-ai/version.txt", f"{version} {time.strftime('%Y-%m-%d %H:%M:%S')}")
        # The client's guide, first thing they see (plain English file name: Windows shows it right).
        z.writestr("mad-ai/HOW_TO_USE.html", guide_text(version))
    unfinished.replace(out)
    (ROOT / "VERSION").write_text(version + "\n", encoding="utf-8")
    size = out.stat().st_size / 1_000_000
    print(f"Done: {out} (version {version}, {len(files) + 1} files, {size:.0f} MB).")
    print("It contains the client's API key" + (" and a Tailscale auth key" if ts_key else "")
          + ": send it privately.")


if __name__ == "__main__":
    main()
