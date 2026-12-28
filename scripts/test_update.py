"""Free test of the update of a client's laptop (scripts/old_version.py), with throw-away folders:

    .venv/bin/python scripts/test_update.py

Makes a laptop with an older MAD AI, then does what a person does on the page of the new version.
Run it after changes to old_version.py, start_demo.py or the data folder.
"""

import os
import re
import sqlite3
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "scripts")]
import make_client_zip  # noqa: E402
import old_version  # noqa: E402
import portable  # noqa: E402

failed = []


def check(what, ok):
    print(f"  {'ok   ' if ok else 'WRONG'} {what}")
    if not ok:
        failed.append(what)


def make_old(folder, cases):
    """An older version's folder: an open database with a write-ahead log, a photo folder, a manual."""
    (folder / "data" / "backups").mkdir(parents=True)
    (folder / "data" / "practice").mkdir()
    (folder / "data" / "email_settings.json").write_text("{}")
    (folder / "data" / "demo_link.html").write_text("old link")
    conn = sqlite3.connect(folder / "data" / old_version.DB)
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("CREATE TABLE cases (id TEXT)")
    conn.executemany("INSERT INTO cases VALUES (?)", [(str(n),) for n in range(cases)])
    conn.commit()
    return conn  # still open: the last rows are only in the -wal file


def person(root, data, *answers, picker=lambda: ""):
    """Run ask() and answer its page. Returns (cases, the pages shown)."""
    pages = []

    def browser(address):
        def click():
            pages.append(urllib.request.urlopen(address).read().decode())
            for a in answers:
                pages.append(urllib.request.urlopen(address, urllib.parse.urlencode(a).encode()).read().decode())
        threading.Thread(target=click).start()
        try:
            urllib.request.urlopen(address.rsplit("/", 1)[0] + "/", b"none=1")
            check("another website cannot press the buttons", False)
        except urllib.error.HTTPError as e:
            check("another website cannot press the buttons", e.code == 404)
    return old_version.ask(root, data, lambda *a: None, browser, picker), pages


def installation(folder, people, cases):
    """A real MAD AI database: people [email], cases {id: (owner email or None, chat text)}."""
    from app import accounts, config, db
    config.DATA_DIR, config.DB_PATH = folder / "data", folder / "data" / old_version.DB
    db.init()
    for email in people:
        accounts.add_user(email.split("@")[0], email, "technician-1", status="active")
    with db.connect() as c:
        for case, (owner, text) in cases.items():
            uid = accounts.find_user(owner)["id"] if owner else None
            c.execute("INSERT INTO cases (id, created_at, equipment_id, equipment_name, site, technician, status, user_id)"
                      " VALUES (?, '2026-12-01', 'x', 'X', '', '', 'open', ?)", (case, uid))
            c.execute("INSERT INTO messages (case_id, created_at, role, api_content, display_text, citations)"
                      " VALUES (?, '2026-12-01', 'user', '[]', ?, '[]')", (case, text))
    return config.DB_PATH


def merge_test(tmp):
    print("Adding another folder to a MAD AI that has cases")
    theirs = installation(tmp / "older mad-ai", ["old@x.com", "rahim@x.com", "karim@x.com"],
                          {"a": ("rahim@x.com", "chat A"), "b": ("karim@x.com", "chat B"), "c": (None, "chat C")})
    mine = installation(tmp / "new mad-ai", ["boss@x.com", "rahim@x.com"], {"z": ("boss@x.com", "chat Z")})
    os.environ["DATA_DIR"] = str(mine.parent)
    before = theirs.read_bytes()
    picks = iter([str(mine.parent), str(theirs.parent.parent), str(theirs.parent.parent)])
    address = old_version.merge_page(tmp / "new mad-ai", mine.parent, lambda *a: None, lambda: next(picks))
    post = lambda **form: urllib.request.urlopen(address, urllib.parse.urlencode(form).encode()).read().decode()
    check("the page asks for the folder", "Where is the other MAD AI" in urllib.request.urlopen(address).read().decode())
    check("its own folder is refused", "No MAD AI cases" in post(pick=1))
    page = post(pick=1)
    check("3 new cases", "3 cases new" in page)
    with sqlite3.connect(mine) as c:
        owners = dict(c.execute("SELECT cases.id, login FROM cases LEFT JOIN users ON users.id = user_id"))
        chats = {r[0] for r in c.execute("SELECT display_text FROM messages")}
        people = [r[0] for r in c.execute("SELECT login FROM users ORDER BY id")]
    check("a case goes to the account with the same email, else to nobody", owners == {"a": "rahim@x.com", "b": None, "c": None, "z": "boss@x.com"})
    check("every chat is here", chats == {"chat A", "chat B", "chat C", "chat Z"})
    check("no accounts were added", people == ["boss@x.com", "rahim@x.com"])
    check("the other folder is unchanged", theirs.read_bytes() == before)
    check("a backup was made", len(list((mine.parent / "backups").glob("before-merge-*"))) == 1)
    installation(tmp / "new mad-ai", ["karim@x.com"], {})
    check("the second time adds nothing twice", "Nothing new" in post(pick=1))
    with sqlite3.connect(mine) as c:
        check("somebody who got an account later now has the case",
              c.execute("SELECT login FROM users JOIN cases ON users.id = user_id WHERE cases.id = 'b'").fetchone() == ("karim@x.com",)
              and c.execute("SELECT COUNT(*) FROM messages").fetchone()[0] == 4)


def versions(tmp):
    """The client's zip: its version is in the file name and inside, and two different packages never share one."""
    print("The version of the client's zip")
    m = make_client_zip
    check("a version is read in any spelling", [m.clean_version(v) for v in ("1.0 beta2", "1.0-beta.2", "1.0 Beta 12", "1.0", "Beta1", "new", "")]
          == ["1.0 Beta 2", "1.0 Beta 2", "1.0 Beta 12", "1.0", None, None, None])
    check("the next versions", [[v for v, _ in m.next_versions(n)] for n in ("1.0 Beta 9", "1.0")]
          == [["1.0 Beta 10", "1.0"], ["1.1 Beta 1", "2.0 Beta 1"]])
    root = tmp / "zip" / "mad-ai"
    for name, text in {"VERSION": "1.0 Beta 1\n", ".env.example": "ANTHROPIC_API_KEY=\nMOCK_AI=1\n", "app/x.py": "1", ".env": "mine",
                       "docs/client-guide/index.html": "guide {VERSION} {FILE_VERSION}", "data/secret": "mine"}.items():
        (root / name).parent.mkdir(parents=True, exist_ok=True)
        (root / name).write_text(text)
    asked = []
    def run(*typed, given=""):
        """One run of the script; typed: the answers to its questions about the version."""
        answers = iter(typed)
        m.input, m.getpass.getpass = lambda q: asked.append(q) or next(answers), lambda q: "sk-ant-test" if "API key" in q else ""
        m.sys.argv = ["x"] + [given] * bool(given)
        m.main()
        return sorted(p.name for p in root.parent.glob("*.zip"))
    old = m.ROOT, m.getpass.getpass, m.sys.argv
    m.ROOT = root
    try:
        check("the version is in the file name", run() == ["mad-ai-client_1.0-beta.1.zip"] and not asked)
        with zipfile.ZipFile(root.parent / "mad-ai-client_1.0-beta.1.zip") as z:
            check("and inside: app, guide and backup mark", z.read("mad-ai/VERSION") == b"1.0 Beta 1\n" and z.read("mad-ai/HOW_TO_USE.html") == b"guide 1.0 Beta 1 1.0-beta.1"
                  and z.read("mad-ai/version.txt").startswith(b"1.0 Beta 1 "))
            check("own settings and data stay out", "mad-ai/data/secret" not in z.namelist() and b"mine" not in z.read("mad-ai/.env"))
        check("nothing changed: the same version again", run() == ["mad-ai-client_1.0-beta.1.zip"] and not asked)
        first = (root.parent / "mad-ai-client_1.0-beta.1.zip").read_bytes()
        (root / "app/x.py").write_text("2")
        names = run("1.0 beta 1", "what", "1.0 beta 2")
        check("a change needs a new version, and keeps asking for it", len(asked) == 3 and names == ["mad-ai-client_1.0-beta.1.zip", "mad-ai-client_1.0-beta.2.zip"])
        check("VERSION is updated, the older zip is untouched", (root / "VERSION").read_text() == "1.0 Beta 2\n"
              and (root.parent / "mad-ai-client_1.0-beta.1.zip").read_bytes() == first)
        (root / "docs/client-guide/index.html").write_text("new guide {VERSION}")
        check("a version given with the command", "mad-ai-client_1.0-beta.3.zip" in run(given="1.0 Beta 3") and len(asked) == 3)
    finally:
        m.ROOT, m.getpass.getpass, m.sys.argv = old
        del m.input


def copies(tmp):
    """The "Copy MAD AI" page: the whole program with its data, to a disk that goes to another computer."""
    print("Copying MAD AI to another disk")
    root, data, disk = tmp / "copy" / "mad-ai", tmp / "copy" / "home" / "MAD AI data", tmp / "copy" / "USB ডিস্ক"
    installation(tmp / "copy" / "x", ["boss@x.com", "rahim@x.com"], {"a": ("rahim@x.com", "chat A")})
    data.parent.mkdir()
    (tmp / "copy" / "x" / "data").rename(data)
    for name in ("VERSION", ".env", "START_DEMO.bat", "app/x.py", "app/__pycache__/x.pyc", ".venv/python", "tools/t", "data/demo_link.html", "manuals/m/m.pdf"):
        (root / name).parent.mkdir(parents=True, exist_ok=True)
        (root / name).write_text({"VERSION": "1.0 Beta 1\n", ".env": "KEY=1\nDATA_DIR=~/MAD AI data\nLAST=2"}.get(name, name))
    for name in ("manuals/up-1/data/tools/page.json", "tailscale/state", "public_url.txt", "backups/old.sqlite3", "email_settings.json"):
        (data / name).parent.mkdir(parents=True, exist_ok=True)
        (data / name).write_text(name)
    disk.mkdir()
    everything = lambda place: {p.relative_to(place): p.read_bytes() for p in place.rglob("*") if p.is_file() and p.suffix not in (".sqlite3-shm", ".sqlite3-wal")}
    before = everything(root), everything(data)
    picks = iter([str(root / "app"), "", str(disk), str(disk)])
    address = portable.copy_page(root, data, lambda *a: None, lambda: next(picks))
    def press(**form):
        page = urllib.request.urlopen(address, urllib.parse.urlencode(form).encode()).read().decode()
        while 'http-equiv="refresh"' in page:
            time.sleep(0.05)
            page = urllib.request.urlopen(address).read().decode()
        return page
    try:
        urllib.request.urlopen(address.rsplit("/", 1)[0] + "/", b"pick=1")
        check("another website cannot start a copy", False)
    except urllib.error.HTTPError as e:
        check("another website cannot start a copy", e.code == 404)
    check("not into its own folder", "own folder" in press(pick=1))
    check("cancelled: the question stays", "Choose the disk" in press(pick=1) and not list(disk.iterdir()))
    page = press(pick=1)
    copy = next(iter(disk.iterdir()))
    check("the page shows the result", "The copy is ready: 1 cases" in page and copy.name.startswith("MAD AI 1.0-beta.1 "))
    names = {p.relative_to(copy).as_posix() for p in copy.rglob("*") if p.is_file()}
    check("program, settings, manuals and data are there", {"START_DEMO.bat", ".env", "app/x.py", "manuals/m/m.pdf", "data/mad_ai.sqlite3",
          "data/email_settings.json", "data/manuals/up-1/data/tools/page.json"} <= names)
    check("what belongs to this computer is not", not [n for n in names if n.startswith((".venv", "tools", "data/tailscale", "data/backups"))
          or n in ("data/public_url.txt", "data/demo_link.html") or "__pycache__" in n])
    check("the copy uses its own data", (copy / ".env").read_text() == "KEY=1\nLAST=2\nDATA_DIR=data\n")
    with sqlite3.connect(copy / "data" / old_version.DB) as c:
        check("accounts and chats are in it", c.execute("SELECT COUNT(*) FROM users").fetchone()[0] == 2
              and c.execute("SELECT display_text FROM messages").fetchall() == [("chat A",)])
    check("nothing changed here", before == (everything(root), everything(data)))
    press(again=1)
    check("a second copy gets its own folder", press(pick=1) and len(list(disk.iterdir())) == 2 and not list(disk.glob("*.part")))
    real, portable._database = portable._database, lambda *a: (_ for _ in ()).throw(OSError("disk taken out"))
    try:
        portable.make_copy(root, data, disk)
        check("a copy that fails leaves nothing behind", False)
    except OSError:
        check("a copy that fails leaves nothing behind", len(list(disk.iterdir())) == 2)
    portable._database = real
    check("a new version finds the copy and takes its data", old_version.in_folder(copy, tmp / "copy" / "none")["cases"] == 1)
    installation(tmp / "copy" / "y", ["boss@x.com", "rahim@x.com"], {})
    check("accounts without a case count too", old_version.in_folder(tmp / "copy" / "y", tmp / "copy" / "none")["cases"] == 0)


def main():
    with tempfile.TemporaryDirectory() as tmp:
        home = Path(tmp) / "Nahid ঢাকা"  # a space and Bangla in the path
        os.environ["HOME"] = os.environ["USERPROFILE"] = str(home)
        old = home / "Downloads" / "mad-ai-client_V4.1" / "mad-ai"
        conn = make_old(old, 33)
        small = make_old(home / "Desktop" / "mad-ai-client_V3" / "mad-ai", 4)
        os.utime(home / "Desktop/mad-ai-client_V3/mad-ai/data" / old_version.DB, (1, 1))
        root = home / "Downloads" / "mad-ai-client" / "mad-ai"
        root.mkdir(parents=True)
        data = home / "MAD AI data"
        before = {p: p.read_bytes() for p in old.rglob("*") if p.is_file() and p.suffix != ".sqlite3-shm"}

        print("First start of the new version")
        check("no data yet: the page is needed", old_version.is_new(data))
        cases, pages = person(root, data, {"none": 1})
        check("'my first MAD AI': nothing copied", cases is None and not data.exists())
        check("the page warns not to delete the older folder", "DO NOT DELETE" in pages[0] and "মুছবেন না" in pages[0])
        check("both older versions are listed, last used first", re.findall(r"Use the data of this folder: (\d+)", pages[0]) == ["33", "4"])

        print("The older folder is chosen")
        data.mkdir()  # as if the app was started once without the older data
        sqlite3.connect(data / old_version.DB).execute("CREATE TABLE cases (id TEXT)")
        (data / "first_admin_password.txt").write_text("admin x")
        check("started once, never logged in: asked again", old_version.is_new(data))
        cases, pages = person(root, data, {"pick": 1}, {"path": str(home / "Documents")}, {"pick": 1},
                              picker=iter([str(root), str(old.parent)]).__next__)
        check("a folder without data gives a message", "No MAD AI cases" in pages[1] and "No MAD AI cases" in pages[2])
        check("the folder around it is fine too: 33 cases", cases == 33 and old_version.count_cases(data / old_version.DB) == 33)
        check("settings came along, old link page and practice did not",
              (data / "email_settings.json").exists() and not (data / "demo_link.html").exists() and not (data / "practice").exists())
        check("the empty database is kept as a backup, its admin password is gone",
              len(list((data / "backups").glob("empty-*"))) == 1 and not (data / "first_admin_password.txt").exists())
        check("the older folder is unchanged", all(p.read_bytes() == b for p, b in before.items()))
        check("nothing half-copied is left", not list(home.glob("*.incoming")))
        check("later starts do not ask", not old_version.is_new(data))

        print("A copy that fails")
        real, old_version.count_cases = old_version.count_cases, lambda db: 1 if "incoming" in str(db) else real(db)
        try:
            old_version.copy_data(old / "data" / old_version.DB, data)
            check("an incomplete copy is refused", False)
        except OSError:
            check("an incomplete copy is refused", True)
        old_version.count_cases = real
        check("and the data here is as before", real(data / old_version.DB) == 33 and not list(home.glob("*.incoming")))

        print("Backup before an update")
        backups = lambda: len(list((data / "backups").glob("before-update-*")))
        old_version.backup_before_update(root, data)
        check("no client package: no backup", backups() == 0)
        (root / "version.txt").write_text("1")
        old_version.backup_before_update(root, data)
        old_version.backup_before_update(root, data)
        check("one backup per new version", backups() == 1)
        conn.close()
        small.close()
        merge_test(Path(tmp))
        versions(Path(tmp))
        copies(Path(tmp))
    print("\n" + (f"{len(failed)} checks FAILED" if failed else "OK: all checks passed."))
    sys.exit(bool(failed))


if __name__ == "__main__":
    main()
