"""Copy MAD AI with all its data to a USB disk or another folder (Nahid, 28 Dec), so it can move to another computer.

The blue start page has a button to copy_page (this computer only). The person chooses a disk or folder; the copy is one
new folder there: the program, its settings (.env, with the API key) and data/ with all cases, photos, accounts and
uploaded manuals. The copy's .env says DATA_DIR=data, so it always uses its own data, on whatever disk or computer it lies.
MAD AI may keep running while it copies. Nothing here is changed. Free check: scripts/test_update.py.
"""

import html
import os
import re
import secrets
import shutil
import sqlite3
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs

import old_version
from make_client_zip import file_version

# Made again by START_DEMO on the other computer (they do not work there), or only for the developer.
SKIP_PROGRAM = {".venv", "venv", "data", "tools", "__pycache__", ".git", "android", "tests"}
# The link of this computer, its own Tailscale login (one login must never run on two computers), the
# signing key of the Android app, practice cases and old copies of the database.
SKIP_DATA = old_version.SKIP | {"tailscale", "android", "practice", "backups"}
SPARE = 50_000_000  # free space that must be left on the disk


class CopyError(Exception):
    """(Bangla, English) for the person."""


def _files(start, skip):
    """[(file, its path below start, size)], without the folders and files named in skip."""
    found = []
    for folder, names, files in os.walk(start):
        names[:] = [n for n in names if not (n in skip and (Path(folder) == Path(start) or n == "__pycache__"))]
        for name in files:
            path = Path(folder) / name
            if (Path(folder) == Path(start) and name in skip) or name.endswith((".sock", ".log")) or not path.is_file():
                continue
            found.append((path, path.relative_to(start), path.stat().st_size))
    return found


def _database(source, target):
    """A complete copy of a database that may be in use; the number of its cases."""
    src, dst = old_version._open(source), sqlite3.connect(target)
    try:
        src.backup(dst)
        whole = dst.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
    finally:
        src.close()
        dst.close()
    if not whole:
        raise OSError("the copy of the database is not complete")
    return old_version.count_cases(target) or 0


def make_copy(root, data, place, progress=lambda done, total: None):
    """Copy everything into a new folder in `place`. Returns (that folder, number of cases)."""
    root, data, place = Path(root).resolve(), Path(data).resolve(), Path(place).resolve()
    if not place.is_dir():
        raise CopyError("এই ফোল্ডারটি পাওয়া যায়নি।", "This folder was not found.")
    if any(place == p or p in place.parents for p in (root, data)):
        raise CopyError("MAD AI-এর নিজের ফোল্ডারের ভিতরে কপি করা যাবে না। অন্য ফোল্ডার বা ডিস্ক বাছুন।",
                        "Not inside MAD AI's own folder. Choose another folder or disk.")
    version = root / "VERSION"
    name = " ".join(["MAD AI", file_version(version.read_text(encoding="utf-8").strip()) if version.exists() else "",
                     time.strftime("%Y-%m-%d")]).replace("  ", " ")
    target, n = place / name, 2
    while target.exists():
        target, n = place / f"{name} ({n})", n + 1
    program = _files(root, SKIP_PROGRAM)
    size = sum(s for _, _, s in program + _files(data, SKIP_DATA)) + (data / old_version.DB).stat().st_size
    if shutil.disk_usage(place).free < size + SPARE:
        raise CopyError(f"এই ডিস্কে জায়গা কম: প্রায় {(size + SPARE) // 1_000_000 + 1} MB লাগবে।",
                        f"Not enough space on this disk: about {(size + SPARE) // 1_000_000 + 1} MB is needed.")
    unfinished = target.with_name(target.name + ".part")  # a stopped copy never looks like a whole one
    shutil.rmtree(unfinished, ignore_errors=True)
    done = 0
    try:
        (unfinished / "data").mkdir(parents=True)
        # The database first: every photo it names is then among the files copied after it.
        cases = _database(data / old_version.DB, unfinished / "data" / old_version.DB)
        for source, path, length in [*program, *((s, Path("data") / p, n) for s, p, n in _files(data, SKIP_DATA))]:
            goal = unfinished / path
            goal.parent.mkdir(parents=True, exist_ok=True)
            try:
                shutil.copyfile(source, goal)
            except FileNotFoundError:
                if source.exists():
                    raise
                continue  # deleted in the app a moment ago
            done += length
            progress(done, size)
        env = unfinished / ".env"
        text = re.sub(r"(?m)^\s*DATA_DIR=.*\n?", "", env.read_text(encoding="utf-8") if env.exists() else "")
        env.write_text(text.rstrip("\n") + "\nDATA_DIR=data\n", encoding="utf-8")
        unfinished.rename(target)
    except BaseException:
        shutil.rmtree(unfinished, ignore_errors=True)
        raise
    return target, cases


# ---------- The page ----------

TITLE = "MAD AI: choose the disk or folder for the copy"


def _page(body, again=False):
    return old_version._page(('<meta http-equiv="refresh" content="1">' if again else "") + body, "MAD AI কপি করুন")


def _start(error="", path_box=False):
    paste = """<form method="post"><p>ফোল্ডারের ঠিকানা এখানে পেস্ট করুন: <small>Paste the folder's address here:</small></p>
<input name="path" required><button name="pasted" value="1">এখানে কপি করুন (Copy to it)</button></form>""" if path_box else ""
    return _page(f"""<h1>MAD AI কপি করুন<small>Copy MAD AI to a USB disk or another computer</small></h1>
<p>একটি USB ডিস্ক বা ফোল্ডার বাছুন। সেখানে একটি নতুন ফোল্ডার হবে: পুরো MAD AI, সব কেস, ছবি, অ্যাকাউন্ট ও আপনার যোগ করা ম্যানুয়াল সহ। এখানকার কিছু বদলাবে না।
<small>Choose a USB disk or a folder. A new folder is made there: the whole MAD AI with all cases, photos, accounts and the manuals you added. Nothing changes here.</small></p>
<p class="warn">⚠ কপিতে সব কেস, অ্যাকাউন্ট ও আপনার API key থাকে। বাইরের কাউকে দেবেন না।
<small>The copy holds all cases, the accounts and your API key. Give it to nobody outside your company.</small></p>
{f'<p class="err">{error}</p>' if error else ""}
<form method="post"><button class="first" name="pick" value="1"><b>📁 ডিস্ক বা ফোল্ডার বাছুন…</b><small>Choose the disk or folder</small></button></form>
{paste}{old_version.WAIT}""")


def _running(done, total):
    share = min(99, 100 * done // max(total, 1))
    return _page(f"""<h1>কপি হচ্ছে… {share}%<small>Copying… do not take the disk out</small></h1>
<div style="background:#ffffff33;border-radius:8px;height:18px"><div style="background:#fff;border-radius:8px;height:18px;width:{share}%"></div></div>
<p>{done // 1_000_000} / {total // 1_000_000} MB. ডিস্কটি খুলবেন না, আর কালো জানালা বন্ধ করবেন না।</p>""", again=True)


def _finished(target, cases):
    return _page(f"""<h1>✓ কপি হয়েছে ({cases}টি কেস)<small>The copy is ready: {cases} cases</small></h1>
<p><code>{html.escape(str(target))}</code></p>
<h2>অন্য কম্পিউটারে চালাতে<small>On the other computer</small></h2>
<ol><li>এই ফোল্ডারটি ওই কম্পিউটারে কপি করুন (যেমন Documents-এ)।<small>Copy this folder to that computer, for example into Documents.</small></li>
<li>তার ভিতরের <b>START_DEMO</b> ডাবল-ক্লিক করুন। ইন্টারনেট লাগবে; প্রথমবার কয়েক মিনিট সময় নেয়।<small>Double-click START_DEMO in it. It needs the internet; the first start takes a few minutes.</small></li>
<li>নতুন কম্পিউটারের ফোন লিংক আলাদা। টেকনিশিয়ানদের নতুন লিংক দিন: অ্যাপে ⋮ → 🖥 MAD AI-এর ঠিকানা।<small>The phone link of the new computer is a different one. Give it to the technicians: in the app ⋮ → MAD AI address.</small></li></ol>
<p class="warn">⚠ এরপর শুধু একটি কম্পিউটারে MAD AI ব্যবহার করুন। দুই কম্পিউটারের কেস নিজে থেকে এক হয় না।
<small>From now on use MAD AI on one computer only. Cases of two computers do not come together by themselves.</small></p>
<form method="post"><button class="plain" name="again" value="1">আরেকটি কপি করুন<small>Make another copy</small></button></form>""")


def copy_page(root, data, say, picker=lambda: old_version.pick_folder(TITLE)):
    """While MAD AI runs: the page that copies it. Returns its address; it ends with this program."""
    secret = "/" + secrets.token_urlsafe(16)  # so that no website can press the buttons
    state = {"step": "start", "error": "", "path_box": False, "done": 0, "total": 1, "target": None, "cases": 0}
    lock = threading.Lock()

    def work(place):
        def progress(done, total):
            state.update(done=done, total=total)
        try:
            state["target"], state["cases"] = make_copy(root, data, place, progress)
            state["step"] = "finished"
            say(f"MAD AI was copied to {state['target']}", "MAD AI কপি হয়েছে।")
        except CopyError as problem:
            state.update(step="start", error=f"{problem.args[0]}<small>{problem.args[1]}</small>")
        except (OSError, sqlite3.Error, shutil.Error) as problem:
            state.update(step="start", error="কপি হয়নি; এখানকার কিছু বদলায়নি। ডিস্কটি লাগানো আছে কিনা দেখে আবার চেষ্টা করুন।"
                         f"<small>The copy did not work; nothing changed here. Check the disk and try again. ({html.escape(str(problem)[:300])})</small>")

    def screen():
        if state["step"] == "running":
            return _running(state["done"], state["total"])
        if state["step"] == "finished":
            return _finished(state["target"], state["cases"])
        return _start(state["error"], state["path_box"])

    class Page(BaseHTTPRequestHandler):
        def do_GET(self):
            known = self.path.rstrip("?") == secret
            body = screen() if known else b""
            self.send_response(200 if known else 404)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_POST(self):
            if self.path != secret:
                self.send_error(404)
                return
            form = parse_qs(self.rfile.read(min(int(self.headers.get("Content-Length") or 0), 10000)).decode("utf-8"))
            with lock:
                if state["step"] != "running":
                    place = None
                    if "path" in form:
                        place = form["path"][0].strip().strip('"')
                    elif "pick" in form:
                        place = picker()
                        state["path_box"] = state["path_box"] or place is None
                    state.update(step="start", error="")
                    if place:
                        state.update(step="running", done=0, total=1)
                        threading.Thread(target=work, args=(place,), daemon=True).start()
            self.send_response(303)  # then a reload never starts a second copy
            self.send_header("Location", secret)
            self.send_header("Content-Length", "0")
            self.end_headers()

        def log_message(self, *args):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Page)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return f"http://127.0.0.1:{server.server_port}{secret}"
