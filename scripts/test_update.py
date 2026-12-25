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
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "scripts")]
import old_version  # noqa: E402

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
    print("\n" + (f"{len(failed)} checks FAILED" if failed else "OK: all checks passed."))
    sys.exit(bool(failed))


if __name__ == "__main__":
    main()
