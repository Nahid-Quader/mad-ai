"""Bring the data of an older MAD AI folder into this version (used by scripts/start_demo.py).

A new version is unzipped into a new folder, so it starts without data while everything is still in
the older folder. As long as this version has no data of its own, the start opens a page that warns
not to delete the older folder, lists the older folders found on this computer and lets the person
choose one. Its data is then COPIED here: cases, photos, records, accounts, email settings. When this
version has cases already, a button on the blue start page opens the same choice (merge_page) and the
cases and chats of the chosen folder are ADDED (app/merge.py). The older folder is never changed. The app itself brings the database up to date when it starts (app/db.py).
"""

import html
import os
import secrets
import shutil
import sqlite3
import subprocess
import sys
import threading
import time
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs

DB = "mad_ai.sqlite3"
# Not copied: made new at every start, or the database itself (copied by SQLite, see copy_data).
SKIP = {"demo_link.html", "public_url.txt", DB, DB + "-wal", DB + "-shm", DB + "-journal"}
SKIP_FOLDERS = {".venv", "venv", "manuals", "node_modules", "backups", "practice", "tools", "AppData", ".git"}


def _open(db):
    """A connection that can only read."""
    return sqlite3.connect(Path(db).resolve().as_uri() + "?mode=ro", uri=True)


def count_cases(db):
    """How many cases a database has; None when it is not a MAD AI database."""
    try:
        conn = _open(db)
        try:
            return conn.execute("SELECT COUNT(*) FROM cases").fetchone()[0]
        finally:
            conn.close()
    except (sqlite3.Error, OSError):
        return None


def _people(db):
    """How many accounts a database has (0 for versions without accounts)."""
    try:
        conn = _open(db)
        try:
            return conn.execute("SELECT COUNT(*) FROM users").fetchone()[0]
        finally:
            conn.close()
    except (sqlite3.Error, OSError):
        return 0


def is_new(data):
    """True while this version has no data of its own: no database yet, or no case and the first
    admin never logged in."""
    db = data / DB
    return not db.exists() or (not count_cases(db) and (data / "first_admin_password.txt").exists())


def _databases(start, depth, end):
    """Every MAD AI database below a folder, not deeper than depth and not after the time `end`."""
    if time.time() > end:
        return
    try:
        entries = list(os.scandir(start))
    except OSError:
        return
    for e in entries:
        try:
            if e.name == DB and e.is_file():
                yield Path(e.path)
            elif depth and e.is_dir(follow_symlinks=False) and e.name not in SKIP_FOLDERS:
                yield from _databases(e.path, depth - 1, end)
        except OSError:
            continue


def _describe(db):
    """{folder, db, cases, used} of a database with cases or with accounts of people, else None."""
    cases = count_cases(db)
    if cases is None or (not cases and _people(db) < 2):  # 1 = only the first admin: never really used
        return None
    folder = db.parent.parent if db.parent.name == "data" else db.parent
    return {"folder": folder, "db": db, "cases": cases, "used": db.stat().st_mtime}


def find(root, data, seconds=3):
    """Older MAD AI folders with cases in the usual places (each searched for a few seconds at most),
    last used first."""
    home = Path.home()
    places = [(root, 1), (root.parent, 3), (root.parent.parent, 3), (home / "MAD AI data", 0)]
    # Copies made with the "Copy MAD AI" button on other disks (scripts/portable.py).
    disks = [Path(f"{d}:/") for d in "DEFGHIJ"] if os.name == "nt" else [Path("/media") / home.name, Path("/Volumes")]
    for disk in disks:
        try:
            places += [(p, 3) for pattern in ("MAD AI*", "*/MAD AI*") for p in disk.glob(pattern)][:10]
        except OSError:  # an empty card reader
            pass
    for base in [home, *home.glob("OneDrive*")]:
        places += [(base / name, 4) for name in ("Downloads", "Desktop", "Documents")]
    found = {}
    for place, depth in places:
        for db in _databases(place, depth, time.time() + seconds):
            db = db.resolve()
            if db.parent != data.resolve() and db not in found:
                found[db] = _describe(db)
    return sorted(filter(None, found.values()), key=lambda f: -f["used"])


def in_folder(folder, data):
    """The data inside a folder the person chose: the MAD AI folder, the folder around it or its data
    folder. None when there is no MAD AI data with cases."""
    found = [_describe(db) for db in _databases(folder, 4, time.time() + 20) if db.parent.resolve() != data.resolve()]
    return max(filter(None, found), key=lambda f: f["used"], default=None)


def copy_data(old_db, data):
    """Copy the data folder around old_db into `data` and return the number of cases. Everything is
    copied and checked next to `data` first: when something fails, nothing here has changed."""
    source, incoming = old_db.parent, data.with_name(data.name + ".incoming")
    shutil.rmtree(incoming, ignore_errors=True)
    try:
        shutil.copytree(source, incoming, ignore=shutil.ignore_patterns(*SKIP, "practice", "*.sock", "*.log"))
        src, dst = _open(old_db), sqlite3.connect(incoming / DB)
        try:
            src.backup(dst)  # complete also when the older version was not closed properly
            whole = dst.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
        finally:
            src.close()
            dst.close()
        cases = count_cases(incoming / DB)
        if not whole or cases is None or cases < (count_cases(old_db) or 0):
            raise OSError("the copy of the database is not complete")
        data.mkdir(parents=True, exist_ok=True)
        # The empty database of this version (if it was started before) makes room, but is kept.
        if (data / DB).exists():
            (incoming / "backups").mkdir(exist_ok=True)
            shutil.move(data / DB, incoming / "backups" / time.strftime("empty-%Y%m%d-%H%M%S.sqlite3"))
        for name in (DB + "-wal", DB + "-shm", "first_admin_password.txt"):
            (data / name).unlink(missing_ok=True)
        shutil.copytree(incoming, data, dirs_exist_ok=True)
        return cases
    finally:
        shutil.rmtree(incoming, ignore_errors=True)


def backup_before_update(root, data, keep=3):
    """Once per new client version (version.txt, written by scripts/make_client_zip.py): a copy of the
    database before the new version changes it. The last `keep` copies stay."""
    version, seen = root / "version.txt", data / "version.txt"
    if not version.exists():
        return
    now = version.read_text(encoding="utf-8")
    if (data / DB).exists() and (not seen.exists() or seen.read_text(encoding="utf-8") != now):
        folder = data / "backups"
        folder.mkdir(exist_ok=True)
        src, dst = _open(data / DB), sqlite3.connect(folder / time.strftime("before-update-%Y%m%d-%H%M%S.sqlite3"))
        try:
            src.backup(dst)
        finally:
            src.close()
            dst.close()
        for old in sorted(folder.glob("before-update-*.sqlite3"))[:-keep]:
            old.unlink()
    data.mkdir(parents=True, exist_ok=True)
    seen.write_text(now, encoding="utf-8")


# ---------- The page where the person chooses ----------

PICK = """import tkinter, tkinter.filedialog
w = tkinter.Tk(); w.withdraw(); w.attributes("-topmost", True)
import sys; print(tkinter.filedialog.askdirectory(parent=w, title=sys.argv[1], mustexist=True) or "")"""


def pick_folder(title="MAD AI: choose the older mad-ai folder"):
    """The computer's own "choose a folder" window. "" = cancelled, None = it cannot be shown."""
    r = subprocess.run([sys.executable, "-c", PICK, title], capture_output=True, text=True, encoding="utf-8",
                       env={**os.environ, "PYTHONIOENCODING": "utf-8"})
    return r.stdout.strip() if r.returncode == 0 else None


STYLE = """body{font:18px/1.55 "Nirmala UI","Noto Sans Bengali",system-ui,sans-serif;margin:0;background:#12355b;color:#fff}
main{max-width:720px;margin:0 auto;padding:28px 20px}h1{font-size:28px;margin:0 0 14px}small{opacity:.8;font-size:15px;display:block}
.warn{background:#ffe9c7;color:#1d232a;border-left:8px solid #ef6c00;border-radius:12px;padding:14px 18px;font-weight:700;font-size:20px}
button{display:block;width:100%;text-align:left;font:inherit;border:0;border-radius:12px;padding:14px 18px;margin:12px 0;background:#fff;color:#12355b;cursor:pointer}
button:disabled{opacity:.6}.first{background:#1565c0;color:#fff}.plain{background:#ffffff22;color:#fff}code{word-break:break-all}
.err{background:#c62828;border-radius:12px;padding:12px 18px}input{font:inherit;width:100%;box-sizing:border-box;padding:10px;border-radius:8px;border:0}"""


WAIT = """<script>for (const f of document.forms) f.onsubmit = () => setTimeout(() => document.querySelectorAll("button").forEach((b) => b.disabled = true));</script>"""


def _page(body, title="MAD AI: পুরনো ভার্সন"):
    return (f'<!DOCTYPE html><html lang="bn"><meta charset="utf-8"><meta name="viewport" content="width=device-width">'
            f"<title>{title}</title><style>{STYLE}</style><main>{body}</main></html>").encode()


def _question(found, error, path_box, merging=False):
    e = lambda v: html.escape(str(v))
    rows = "".join(
        f'<form method="post"><button class="first" name="use" value="{e(f["db"])}"><b>✓ এই ফোল্ডারের ডেটা {"যোগ করুন" if merging else "আনুন"} ({f["cases"]}টি কেস)</b>'
        f'<small>{"Add" if merging else "Use"} the data of this folder: {f["cases"]} cases, last used {time.strftime("%d %b %Y", time.localtime(f["used"]))}</small>'
        f'<code>{e(f["folder"])}</code></button></form>' for f in found[:6])
    paste = ("""<form method="post"><p>ফোল্ডারের ঠিকানা এখানে পেস্ট করুন: <small>Paste the folder's address here:</small></p>
<input name="path" required><button name="pasted" value="1">এই ফোল্ডার (Use it)</button></form>""" if path_box else "")
    if merging:
        return _page(f"""<h1>আরেকটি MAD AI ফোল্ডারের ডেটা যোগ করুন<small>Add the data of another MAD AI folder</small></h1>
<p>যে MAD AI ফোল্ডারের কেস ও চ্যাট এখানে আনতে চান সেটি বাছুন। এখানকার কেস থাকবে, ওই ফোল্ডারটিও বদলাবে না।
<small>Where is the other MAD AI on this computer? Choose its folder. Its cases and chats are added to the ones here; that folder stays as it is.</small></p>
{f'<p class="err">{error}</p>' if error else ""}
{rows}
<form method="post"><button name="pick" value="1"><b>📁 ফোল্ডার বাছুন…</b><small>Choose the folder</small></button></form>
{paste}{WAIT}""")
    return _page(f"""<h1>আগে কি MAD AI ব্যবহার করেছেন?<small>Did you use MAD AI before, on this or another computer?</small></h1>
<p class="warn">⚠ পুরনো MAD AI ফোল্ডারটি মুছবেন না! আপনার সব কেস, ছবি ও রেকর্ড সেখানে আছে।
<small>DO NOT DELETE the older MAD AI folder. All your cases, photos and records are in it.</small></p>
{f'<p class="err">{error}</p>' if error else ""}
<p>{"পুরনো ভার্সন পাওয়া গেছে। বেছে নিন, বাকিটা MAD AI নিজে করবে।" if found else "পুরনো mad-ai ফোল্ডারটি বেছে নিন, বাকিটা MAD AI নিজে করবে।"}
<small>Choose the older folder; MAD AI does the rest. The data is copied, the older folder stays as it is.</small></p>
{rows}
<form method="post"><button name="pick" value="1"><b>📁 {"অন্য ফোল্ডার বাছুন" if found else "পুরনো ফোল্ডার বাছুন"}…</b><small>Choose {"another" if found else "the older"} folder</small></button></form>
{paste}
<p>আগে অন্য কম্পিউটারে ব্যবহার করতেন? সেখানে MAD AI চালু করে নীল পাতার <b>💾 MAD AI কপি করুন</b> চাপুন, তারপর সেই কপিটি এখানে বেছে নিন।
<small>Was it on another computer? Start MAD AI there and press "Copy MAD AI" on the blue page; then choose that copy here.</small></p>
<form method="post"><button class="plain" name="none" value="1">না, এই প্রথম MAD AI ব্যবহার করছি<small>No, this is my first MAD AI</small></button></form>
{WAIT}""")


def _finished(cases):
    text = "" if cases is None else f"""<h1>✓ {cases}টি কেস আনা হয়েছে<small>{cases} cases are here now, with their photos and records</small></h1>
<p class="warn">পুরনো ফোল্ডারটি এখনই মুছবেন না: আগে অ্যাপে আপনার কেসগুলো দেখে নিন।
<small>Do not delete the older folder yet: first check your cases in the app.</small></p>"""
    return _page(text + """<p>MAD AI চালু হচ্ছে। এক মিনিটের মধ্যে নীল পাতা (QR কোড) খুলবে; এই পাতাটি বন্ধ করতে পারেন।
<small>MAD AI is starting. The page with the QR code opens within a minute; you can close this one.</small></p>""")


def _merged(folder, done):
    """The answer page after a merge (done: the summary of scripts/import_data.py)."""
    return _page(f"""<h1>✓ ডেটা যোগ হয়েছে<small>The data was added</small></h1>
<p><b>{html.escape(done)}</b><br><code>{html.escape(str(folder))}</code></p>
<p>এখানকার কিছু মোছা হয়নি, আর আগের ডেটাবেসের একটি কপি রাখা হয়েছে। যাদের একই ইমেইলে এখানে অ্যাকাউন্ট আছে তারা নিজের কেস দেখবেন; বাকি কেস শুধু অ্যাডমিন দেখেন।
<small>Nothing here was deleted, and a copy of the database from before is kept. People who have an account here with the same email see their own cases; the other cases are seen by admins only.</small></p>
<p class="warn">পুরনো ফোল্ডারটি এখনই মুছবেন না: আগে অ্যাপে কেসগুলো দেখে নিন।
<small>Do not delete the older folder yet: first check the cases in the app.</small></p>
<form method="get"><button class="plain">আরেকটি ফোল্ডার যোগ করুন<small>Add another folder</small></button></form>""")


def merge_into(db):
    """Add another MAD AI's data to the running one, in a program of its own. Returns its summary."""
    r = subprocess.run([sys.executable, str(Path(__file__).with_name("import_data.py")), str(db)],
                       capture_output=True, text=True, encoding="utf-8", env={**os.environ, "PYTHONIOENCODING": "utf-8"})
    if r.returncode:
        raise OSError((r.stderr.strip().splitlines() or ["the merge stopped"])[-1])
    return r.stdout.strip().splitlines()[0]


def _serve(root, data, say, picker, merge=None):
    """The page on this computer only. Without merge it is the question of the first start: the data
    is copied and state["done"] is set. With merge (a function) the data is added to what is here, and
    the page stays open as long as MAD AI runs. Returns (server, address, state)."""
    secret = "/" + secrets.token_urlsafe(16)  # so that no website can press the buttons
    state = {"found": None, "path_box": False, "done": threading.Event(), "cases": None}
    lock = threading.Lock()

    def question(error=""):
        if state["found"] is None or merge:
            state["found"] = find(root, data)
        return _question(state["found"], error, state["path_box"], bool(merge))

    def bring(old):
        """The answer page after copying, or the question again with what went wrong."""
        if not old:
            return question("এই ফোল্ডারে MAD AI-এর কোনো কেস পাওয়া যায়নি। যে ফোল্ডারে START_DEMO আছে সেটি বাছুন।"
                            "<small>No MAD AI cases in this folder. Choose the folder that has START_DEMO in it.</small>")
        try:
            if merge:
                say(f"Adding the data of {old['folder']} ...", "ডেটা যোগ হচ্ছে...")
                return _merged(old["folder"], merge(old["db"]))
            say(f"Copying the data of {old['folder']} ...", "ডেটা কপি হচ্ছে...")
            state["cases"] = copy_data(old["db"], data)
        except (OSError, sqlite3.Error, shutil.Error) as problem:
            return question(f"আনা যায়নি; কোনো ডেটা বদলায়নি। পুরনো MAD AI-এর কালো জানালা বন্ধ করে আবার চেষ্টা করুন।"
                            f"<small>It did not work; no data was changed. Close the older MAD AI window and try again. ({html.escape(str(problem)[:300])})</small>")
        state["done"].set()
        return _finished(state["cases"])

    class Page(BaseHTTPRequestHandler):
        def _send(self, body, status=200):
            self.send_response(status)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            if self.path.rstrip("?") != secret:
                return self._send(b"", 404)
            with lock:
                page = question()
            self._send(page)

        def do_POST(self):
            if self.path != secret:
                return self._send(b"", 404)
            form = parse_qs(self.rfile.read(min(int(self.headers.get("Content-Length") or 0), 10000)).decode("utf-8"))
            with lock:
                if state["found"] is None:
                    state["found"] = find(root, data)
                if state["done"].is_set():
                    page = _finished(state["cases"])
                elif "none" in form and not merge:
                    page = _finished(None)
                    state["done"].set()
                elif "use" in form:  # the folder's own address, so a list that changed cannot mix them up
                    page = bring(next((f for f in state["found"] if str(f["db"]) == form["use"][0]), None))
                elif "path" in form:
                    page = bring(in_folder(Path(form["path"][0].strip().strip('"')), data))
                else:
                    folder = picker()
                    state["path_box"] = state["path_box"] or folder is None
                    page = bring(in_folder(Path(folder), data)) if folder else question()
            self._send(page)

        def log_message(self, *args):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Page)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server, f"http://127.0.0.1:{server.server_port}{secret}", state


def merge_page(root, data, say, picker=pick_folder, merge=merge_into):
    """While MAD AI runs: the page that adds the data of another MAD AI folder. Returns its address
    (the blue start page has a button to it). It ends with this program."""
    return _serve(root, data, say, picker, merge)[1]


def ask(root, data, say, open_page=webbrowser.open, picker=pick_folder):
    """Show the page and wait for the choice. Returns the number of cases copied, or None."""
    os.system("")  # Windows: lets this window show bold text
    bold = lambda text: f"\033[1;33m{text}\033[0m"
    line = "=" * 60
    say(bold(f"{line}\nDID YOU USE AN OLDER MAD AI ON THIS COMPUTER?\n"
             f"DO NOT DELETE THE OLDER FOLDER: all your cases are in it.\n{line}"),
        bold("পুরনো MAD AI ফোল্ডার মুছবেন না: আপনার সব কেস সেখানে আছে।"))
    say("Looking for older versions...", "পুরনো ভার্সন খোঁজা হচ্ছে...")
    server, address, state = _serve(root, data, say, picker)
    try:
        say(bold("CHOOSE IN THE BROWSER PAGE THAT OPENS NOW") + f"\n(if it does not open: {address})",
            bold("এখন ব্রাউজারে যে পাতা খুলছে সেখানে বেছে নিন।"))
        open_page(address)
        while not state["done"].wait(0.5):  # short waits: Ctrl+C works on Windows
            pass
        time.sleep(1)  # the last page is still being sent
    finally:
        server.shutdown()
        server.server_close()
    if state["cases"] is not None:
        say(bold(f"{state['cases']} cases are here now. Keep the older folder until you have checked them."),
            bold(f"{state['cases']}টি কেস আনা হয়েছে। যাচাই না করা পর্যন্ত পুরনো ফোল্ডার রাখুন।"))
    return state["cases"]
