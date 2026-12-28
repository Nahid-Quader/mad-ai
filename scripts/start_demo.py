"""One-click demo: start MAD AI on this laptop and give phones a secure link.

Started by START_DEMO.bat (Windows: double-click it). What it does:
1. First time only: makes the .venv folder and installs the packages (1-3 minutes).
2. Checks .env: asks for the Anthropic API key only if it is missing (the client package from
   scripts/make_client_zip.py already has it). The link is public: people log in with their own
   account, which an admin approves (app/accounts.py).
3. Starts the app on this laptop only (127.0.0.1:8000).
4. The phone link. Normally the PERMANENT link from Tailscale Funnel (free): an https address
   such as https://mad-ai.tail1a2b3.ts.net that stays the same on every start, so phones and the
   installed phone app keep working. First start only: Tailscale is installed (Windows: the
   official installer, Windows asks for permission; Linux: a copy in tools/ that needs no admin
   rights), the owner signs in once with a free Tailscale account, and switches Funnel on once
   (both pages open in the browser). Backup, used only when Tailscale cannot be used or
   DEMO_LINK=cloudflare is set in .env: a Cloudflare Quick Tunnel (no account; the link changes on
   every start; cloudflared is downloaded once into tools/).
5. Opens a page with the link and a QR code to scan. Until the first admin has chosen a password,
   the page also shows the first admin's login.
Before step 3, while this version has no data yet: a page asks for the folder of an older MAD AI and
copies its data (scripts/old_version.py).
Closing the window stops everything.
"""

import json
import os
import platform
import re
import shutil
import socket
import subprocess
import sys
import tarfile
import threading
import time
import urllib.request
import webbrowser
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
VENV = ROOT / ".venv"
TOOLS = ROOT / "tools"
PORT = 8000
LOCAL = f"http://127.0.0.1:{PORT}"


def say(en, bn=""):
    print(f"\n{en}" + (f"\n{bn}" if bn else ""), flush=True)


def stop(en, bn=""):
    say("STOPPED: " + en, bn)
    sys.exit(1)


# ---------- 1. packages (first start only) ----------

def venv_python():
    return VENV / ("Scripts/python.exe" if os.name == "nt" else "bin/python")


def _works(py):
    """False for a .venv that came along from another computer: it points to a Python that is not here."""
    try:
        return subprocess.run([str(py), "-c", "import sys"], capture_output=True).returncode == 0
    except OSError:
        return False


def ensure_venv():
    """Re-run this script inside .venv, creating it and installing packages when needed."""
    if sys.version_info < (3, 11):
        stop("Python 3.11 or newer is needed. Install it from python.org and try again.",
             "Python 3.11 বা নতুন লাগবে। python.org থেকে ইনস্টল করে আবার চালান।")
    py = venv_python()
    marker = VENV / "requirements.done"
    req = (ROOT / "requirements.txt").read_text()
    inside = Path(sys.prefix).resolve() == VENV.resolve()
    if not inside and VENV.exists() and not _works(py):
        shutil.rmtree(VENV, ignore_errors=True)
    if not py.exists() or not marker.exists() or marker.read_text() != req:
        say("Installing MAD AI (first time, 1-3 minutes)...",
            "MAD AI ইনস্টল হচ্ছে (প্রথমবার, ১-৩ মিনিট)...")
        if not py.exists():
            subprocess.run([sys.executable, "-m", "venv", str(VENV)], check=True)
        subprocess.run([str(py), "-m", "pip", "install", "-q", "--disable-pip-version-check",
                        "-r", str(ROOT / "requirements.txt")], check=True)
        marker.write_text(req)
    if not inside:
        try:
            sys.exit(subprocess.call([str(py), str(Path(__file__).resolve())] + sys.argv[1:]))
        except KeyboardInterrupt:  # Ctrl+C reaches the inner run too; it cleans up itself
            sys.exit(0)


# ---------- 2. settings ----------

def set_env_value(path, key, value):
    """Write KEY=value into .env, replacing the existing KEY= line (or adding one)."""
    lines = path.read_text(encoding="utf-8").splitlines()
    for n, line in enumerate(lines):
        if line.strip().startswith(key + "="):
            lines[n] = f"{key}={value}"
            break
    else:
        lines.append(f"{key}={value}")
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def check_settings():
    """Make sure .env has what the demo needs, asking only for a missing API key."""
    from dotenv import dotenv_values
    env = ROOT / ".env"
    if not env.exists():
        shutil.copy(ROOT / ".env.example", env)
    values = dotenv_values(env)
    if values.get("MOCK_AI") != "1" and not (values.get("ANTHROPIC_API_KEY") or "").strip():
        say("Paste the Anthropic API key you were given (right-click to paste), then press Enter:",
            "আপনাকে দেওয়া Anthropic API key এখানে পেস্ট করুন (right-click), তারপর Enter চাপুন:")
        key = input("> ").strip()
        if not key.startswith("sk-ant-"):
            stop("That does not look like a Anthropic API key (it starts with sk-ant-).",
                 "এটি Anthropic API key নয় (key শুরু হয় sk-ant- দিয়ে)।")
        set_env_value(env, "ANTHROPIC_API_KEY", key)
    values = dotenv_values(env)
    values.update({k: v for k, v in os.environ.items() if k in values})  # same rule as the app
    return values


# ---------- 3. cloudflared (downloaded once) ----------

def get_cloudflared():
    found = shutil.which("cloudflared")
    if found:
        return found
    system = platform.system()
    exe = TOOLS / ("cloudflared.exe" if system == "Windows" else "cloudflared")
    if exe.exists():
        return str(exe)
    arm = platform.machine().lower() in ("arm64", "aarch64")
    name = {"Windows": "cloudflared-windows-amd64.exe",
            "Darwin": f"cloudflared-darwin-{'arm64' if arm else 'amd64'}.tgz",
            "Linux": f"cloudflared-linux-{'arm64' if arm else 'amd64'}"}.get(system)
    if not name:
        stop(f"No cloudflared download for {system}.")
    say("Downloading cloudflared from Cloudflare (first time, about 30 MB)...",
        "Cloudflare থেকে cloudflared নামানো হচ্ছে (প্রথমবার, প্রায় ৩০ MB)...")
    TOOLS.mkdir(exist_ok=True)
    url = "https://github.com/cloudflare/cloudflared/releases/latest/download/" + name
    tmp = TOOLS / (name + ".part")
    try:
        urllib.request.urlretrieve(url, tmp)
    except OSError as e:
        stop(f"Download failed ({e}). Check the internet connection.",
             "ডাউনলোড হয়নি। ইন্টারনেট সংযোগ দেখুন।")
    if name.endswith(".tgz"):
        with tarfile.open(tmp) as t:
            t.extract("cloudflared", TOOLS, filter="data")
        tmp.unlink()
    else:
        tmp.replace(exe)
    exe.chmod(0o755)
    return str(exe)


def make_desktop_shortcut():
    """Windows: put a "MAD AI Demo" shortcut on the desktop. Written at every start, so that
    after an update it opens this version and not the older one."""
    if os.name != "nt":
        return
    here = str(ROOT).replace("'", "''")
    ps = ("$d = [Environment]::GetFolderPath('Desktop'); $p = Join-Path $d 'MAD AI Demo.lnk'; "
          "$s = (New-Object -ComObject WScript.Shell).CreateShortcut($p); "
          f"$s.TargetPath = '{here}\\START_DEMO.bat'; $s.WorkingDirectory = '{here}'; $s.Save()")
    subprocess.run(["powershell", "-NoProfile", "-Command", ps], capture_output=True)


# ---------- 3b. Tailscale Funnel: the permanent link ----------

TS_STATE = ROOT / "data" / "tailscale"   # our own Tailscale's login (Linux copy only); never in git


def ts_run(cmd, *args, timeout=30):
    return subprocess.run(cmd + list(args), capture_output=True, text=True, timeout=timeout,
                          encoding="utf-8", errors="replace")


def ts_status(cmd):
    """Tailscale's state as a dict ({} when its service does not answer)."""
    try:
        r = ts_run(cmd, "status", "--json")
        return json.loads(r.stdout) if r.stdout.strip().startswith("{") else {}
    except (OSError, subprocess.TimeoutExpired, ValueError):
        return {}


def ts_download_linux():
    """Linux: Tailscale's official static programs into tools/tailscale (checked with the
    published checksum). Runs as this user, no admin rights."""
    import hashlib
    folder = TOOLS / "tailscale"
    if (folder / "tailscale").exists() and (folder / "tailscaled").exists():
        return folder
    arch = {"x86_64": "amd64", "amd64": "amd64", "aarch64": "arm64", "arm64": "arm64"}.get(
        platform.machine().lower())
    if not arch:
        raise RuntimeError(f"no Tailscale download for {platform.machine()}")
    say("Downloading Tailscale (first time, about 30 MB)...", "Tailscale নামানো হচ্ছে (প্রথমবার)...")
    base = "https://pkgs.tailscale.com/stable/"
    with urllib.request.urlopen(base + "?mode=json", timeout=30) as r:
        name = json.load(r)["Tarballs"][arch]
    TOOLS.mkdir(exist_ok=True)
    tgz = TOOLS / name
    urllib.request.urlretrieve(base + name, tgz)
    with urllib.request.urlopen(base + name + ".sha256", timeout=30) as r:
        want = r.read().decode().split()[0]
    if hashlib.sha256(tgz.read_bytes()).hexdigest() != want:
        tgz.unlink()
        raise RuntimeError("Tailscale download is damaged (checksum)")
    folder.mkdir(exist_ok=True)
    with tarfile.open(tgz) as t:
        for m in t.getmembers():
            if m.name.endswith(("/tailscale", "/tailscaled")):
                m.name = Path(m.name).name
                t.extract(m, folder, filter="data")
    tgz.unlink()
    return folder


def ts_install_windows(has_key=False):
    """Windows: ask once, then run Tailscale's official installer (signature checked). has_key:
    .env has a Tailscale auth key, so nobody signs in (the script joins the account itself)."""
    say("For a PERMANENT phone link MAD AI uses Tailscale (free). Install it now? [Y/n]",
        "স্থায়ী লিংকের জন্য Tailscale (ফ্রি) লাগবে। এখন ইনস্টল করবেন? [Y/n]")
    if input("> ").strip().lower().startswith("n"):
        set_env_value(ROOT / ".env", "DEMO_LINK", "cloudflare")  # do not ask again
        return None
    with urllib.request.urlopen("https://pkgs.tailscale.com/stable/?mode=json", timeout=30) as r:
        name = json.load(r)["Exes"][0]
    exe = Path(os.environ.get("TEMP", str(TOOLS))) / name
    say("Downloading Tailscale...", "Tailscale নামানো হচ্ছে...")
    urllib.request.urlretrieve("https://pkgs.tailscale.com/stable/" + name, exe)
    check = subprocess.run(["powershell", "-NoProfile", "-Command",
                            f"(Get-AuthenticodeSignature '{exe}').SignerCertificate.Subject"],
                           capture_output=True, text=True)
    if "Tailscale" not in check.stdout:
        exe.unlink()
        raise RuntimeError("the Tailscale installer is not signed by Tailscale")
    say("The Tailscale installer opens now: click Install (and Yes when Windows asks).",
        "Tailscale ইনস্টলার খুলছে: Install চাপুন (Windows জিজ্ঞেস করলে Yes)।")
    subprocess.run([str(exe)])
    exe.unlink(missing_ok=True)
    # Tailscale's own app opens after its installer and asks to log in. With the auth key nobody
    # has to (tested 16 Dec): say so, and wait until that window is closed.
    if has_key:
        say("Tailscale's own window may open and ask you to log in. You do NOT need to log in: close "
            "that window. Then type Y here and press Enter.",
            "Tailscale-এর নিজের উইন্ডো খুলে লগইন করতে বলতে পারে। লগইন করার দরকার নেই: উইন্ডোটি বন্ধ করুন। "
            "তারপর এখানে Y লিখে Enter চাপুন।")
    else:
        say("Tailscale's own window may open: close it. MAD AI opens the sign-in page itself next. "
            "Then type Y here and press Enter.",
            "Tailscale-এর নিজের উইন্ডো খুললে বন্ধ করুন। লগইনের পেজ MAD AI নিজেই পরে খুলবে। "
            "তারপর এখানে Y লিখে Enter চাপুন।")
    while not input("> ").strip().lower() in ("y", "yes", ""):
        say("Type Y and press Enter when the Tailscale window is closed.",
            "Tailscale উইন্ডো বন্ধ হলে Y লিখে Enter চাপুন।")
    return find_windows_tailscale()


def find_windows_tailscale():
    for c in (shutil.which("tailscale"), os.path.expandvars(r"%ProgramFiles%\Tailscale\tailscale.exe")):
        if c and Path(c).exists():
            return c
    return None


def ts_command(processes, has_key=False):
    """The tailscale command to use, starting our own copy of its service on Linux when the
    computer has none. Adds started background programs to processes. None = not available."""
    system = platform.system()
    if system == "Windows":
        exe = find_windows_tailscale() or ts_install_windows(has_key)
        if not exe:
            return None
        for _ in range(30):  # a fresh install needs a moment before its service answers
            if ts_status([exe]):
                return [exe]
            time.sleep(1)
        return [exe]
    if system == "Darwin":  # the Tailscale app from the App Store / tailscale.com
        exe = shutil.which("tailscale") or "/Applications/Tailscale.app/Contents/MacOS/Tailscale"
        return [exe] if Path(exe).exists() else None
    # Linux: the computer's own Tailscale if its service runs, else our copy as this user.
    if shutil.which("tailscale") and ts_status(["tailscale"]):
        return ["tailscale"]
    folder = ts_download_linux()
    TS_STATE.mkdir(parents=True, exist_ok=True)
    sock = TS_STATE / "tailscaled.sock"
    log = open(TS_STATE / "tailscaled.log", "a")
    processes.append(subprocess.Popen(
        [str(folder / "tailscaled"), "--tun=userspace-networking", f"--statedir={TS_STATE}",
         f"--socket={sock}"], stdout=log, stderr=log))
    cmd = [str(folder / "tailscale"), f"--socket={sock}"]
    for _ in range(30):
        if ts_status(cmd):
            return cmd
        time.sleep(1)
    raise RuntimeError("Tailscale's service did not start (see data/tailscale/tailscaled.log)")


def read_lines(proc, on_line):
    """Read a program's output in the background (or it blocks when the pipe fills up)."""
    def loop():
        for line in proc.stdout:
            on_line(line)
    threading.Thread(target=loop, daemon=True).start()


def ts_login(cmd, authkey="", name="mad-ai"):
    """First start only: join a Tailscale account, with the auth key from .env when there is one
    (no browser), else by signing in in the browser."""
    for _ in range(20):  # a just-started service says "NoState" / "Starting" for a few seconds
        state = ts_status(cmd).get("BackendState")
        if state == "Running":
            return
        if state in ("NeedsLogin", "NeedsMachineAuth", "Stopped"):
            break
        time.sleep(1)
    if authkey:
        say("Joining the MAD AI Tailscale account (first time only)...",
            "Tailscale অ্যাকাউন্টে যুক্ত হচ্ছে (শুধু প্রথমবার)...")
        r = ts_run(cmd, "up", f"--authkey={authkey}", f"--hostname={name}", timeout=120)
        if ts_status(cmd).get("BackendState") == "Running":
            return
        raise RuntimeError("the Tailscale auth key did not work (used or expired?): "
                           + (r.stderr or r.stdout).strip()[:200])
    say("Sign in to Tailscale in the browser that opens now (free account; only the first time).",
        "যে ব্রাউজার খুলবে সেখানে Tailscale-এ লগইন করুন (ফ্রি অ্যাকাউন্ট; শুধু প্রথমবার)।")
    up = subprocess.Popen(cmd + ["up", f"--hostname={name}"], stdout=subprocess.PIPE,
                          stderr=subprocess.STDOUT, text=True, encoding="utf-8", errors="replace")
    opened = set()

    def on_line(line):
        m = re.search(r"https://login\.tailscale\.com/\S+", line)
        if m and m.group(0) not in opened:
            opened.add(m.group(0))
            say("Login page: " + m.group(0))
            webbrowser.open(m.group(0))
    read_lines(up, on_line)
    deadline = time.time() + 600
    while time.time() < deadline and ts_status(cmd).get("BackendState") != "Running":
        time.sleep(2)
    if up.poll() is None:
        up.terminate()
    if ts_status(cmd).get("BackendState") != "Running":
        raise RuntimeError("Tailscale sign-in was not finished")


def ts_funnel_allowed(cmd):
    """Has this machine got permission for Funnel (switched on once in the browser)?"""
    caps = (ts_status(cmd).get("Self") or {}).get("CapMap") or {}
    return "funnel" in caps or any("funnel-ports" in c for c in caps)


def start_tailscale(port, processes, settings):
    """The permanent link: Tailscale Funnel to this computer's MAD AI. Returns the link."""
    cmd = ts_command(processes, bool((settings.get("TAILSCALE_AUTHKEY") or "").strip()))
    if not cmd:
        return None
    ts_login(cmd, (settings.get("TAILSCALE_AUTHKEY") or "").strip(),
             (settings.get("TAILSCALE_NAME") or "mad-ai").strip() or "mad-ai")
    found, opened = {}, set()

    def on_line(line):
        m = re.search(r"https://login\.tailscale\.com/f/\S+", line)  # Funnel not switched on yet
        if m and m.group(0) not in opened:
            opened.add(m.group(0))
            say("Switch on Funnel (one click, only the first time) in the browser page that opens:\n"
                + m.group(0), "ব্রাউজারে Funnel চালু করুন (একবার ক্লিক, শুধু প্রথমবার)।")
            webbrowser.open(m.group(0))
        m = re.search(r"https://[a-z0-9.-]+\.ts\.net", line)
        if m:
            found["link"] = m.group(0)

    def run_funnel():
        f = subprocess.Popen(cmd + ["funnel", str(port)], stdout=subprocess.PIPE,
                             stderr=subprocess.STDOUT, text=True, encoding="utf-8", errors="replace")
        processes.append(f)
        read_lines(f, on_line)
        return f

    funnel = run_funnel()
    started = time.time()
    deadline = started + 600  # includes switching Funnel on in the browser
    while "link" not in found and time.time() < deadline:
        time.sleep(1)
        # The command prints its address only to a terminal (16 Dec: nothing in a pipe): once it
        # has run for a few seconds with permission, the address is this machine's own name.
        if time.time() - started > 5 and funnel.poll() is None and ts_funnel_allowed(cmd):
            name = ((ts_status(cmd).get("Self") or {}).get("DNSName") or "").rstrip(".")
            if name:
                found["link"] = "https://" + name
                break
        # Seen 16 Dec: after Funnel was switched on in the browser the waiting command did not
        # notice. Once the permission is there, start the command again.
        if opened and ts_funnel_allowed(cmd) and "link" not in found:
            time.sleep(3)
            if "link" in found:
                break
            funnel.terminate()
            processes.remove(funnel)
            opened.clear()
            funnel = run_funnel()
            started = time.time()
        if funnel.poll() is not None and "link" not in found:
            break
    if "link" not in found:
        raise RuntimeError("Tailscale Funnel did not start")
    return found["link"]


def start_cloudflare(port, processes):
    """The backup link: a Cloudflare Quick Tunnel (changes on every start). Returns the link."""
    cloudflared = get_cloudflared()
    tunnel = subprocess.Popen([cloudflared, "tunnel", "--no-autoupdate", "--url", f"http://127.0.0.1:{port}"],
                              stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                              encoding="utf-8", errors="replace")
    processes.append(tunnel)
    found = {}

    def on_line(line):
        m = re.search(r"https://[a-z0-9-]+\.trycloudflare\.com", line)
        if m and "link" not in found:
            found["link"] = m.group(0)
    read_lines(tunnel, on_line)
    deadline = time.time() + 90
    while "link" not in found and time.time() < deadline and tunnel.poll() is None:
        time.sleep(0.5)
    return found.get("link")


# ---------- 4. keep the laptop awake while the demo runs ----------

def keep_awake():
    if os.name == "nt":
        import ctypes  # ES_CONTINUOUS | ES_SYSTEM_REQUIRED: no sleep while this window is open
        ctypes.windll.kernel32.SetThreadExecutionState(0x80000000 | 0x00000001)
    elif platform.system() == "Darwin":
        subprocess.Popen(["caffeinate", "-i", "-w", str(os.getpid())])


# ---------- 5. the page with the link and QR code ----------

def data_folder(settings):
    """The app's data folder (same rule as app/config.py)."""
    default = ROOT / "data" / "practice" if settings.get("PRACTICE") == "1" else ROOT / "data"
    return ROOT / Path(settings.get("DATA_DIR") or default).expanduser()


def first_admin(settings):
    """(login, password) of the first admin while the password was never changed, else None. The app
    writes this file into its data folder at the first start and deletes it after the change."""
    try:
        login, password = (data_folder(settings) / "first_admin_password.txt").read_text(encoding="utf-8").split()
        return login, password
    except (OSError, ValueError):
        return None


def app_version():
    file = ROOT / "VERSION"
    return file.read_text(encoding="utf-8").strip() if file.exists() else ""


def write_link_page(link, admin=None, permanent=False, no_data=False, merge_page="", copy_page=""):
    import html
    import qrcode
    import qrcode.image.svg
    svg = qrcode.make(link, image_factory=qrcode.image.svg.SvgPathImage, box_size=12).to_string(
        encoding="unicode")
    e = html.escape
    first = "" if not admin else f"""<div class="first"><b>প্রথমবার: এখনই Admin হিসেবে লগইন করুন (First start: log in as the admin now)</b>
<p>Login: <span class="code">{e(admin[0])}</span><br>Password: <span class="code">{e(admin[1])}</span></p>
<p>তারপর নিজের ইমেইল ও পাসওয়ার্ড দিন। এর আগে এই পাতা কাউকে দেখাবেন না। (Then give your own email and password. Show this page to nobody before that.)</p></div>"""
    older = "" if not no_data else """<div class="first"><b>⚠ আগে MAD AI ব্যবহার করেছেন? পুরনো ফোল্ডারটি মুছবেন না! (Used MAD AI before? DO NOT DELETE the older folder.)</b>
<p>আপনার কেসগুলো সেখানে আছে। আনতে চাইলে Admin হিসেবে লগইন করার আগে কালো জানালাটি বন্ধ করে START_DEMO আবার চালান এবং পুরনো ফোল্ডারটি বাছুন।
(Your cases are in it. To bring them here, before you log in as the admin: close the black window, start START_DEMO again and choose the older folder.)</p></div>"""
    add = "" if no_data or not merge_page else f"""<a style="display:inline-block;background:#fff;color:#12355b;padding:8px 14px;border-radius:8px;font-weight:700;text-decoration:none" href="{e(merge_page)}">📂 আরেকটি MAD AI ফোল্ডারের ডেটা যোগ করুন (Add data from another MAD AI folder)</a> এই কম্পিউটারের অন্য MAD AI-এর কেস ও চ্যাট এখানে আনে; কিছু মোছে না।</li>
<li>"""
    notice = ""
    if copy_page and not admin:  # not at the very first start: nothing to copy yet, and the admin's password is on the page
        notice = f"""<dialog id="copynote"><h2>💾 MAD AI অন্য কম্পিউটারে নিতে চান?<small>Moving MAD AI to another computer?</small></h2>
<p><b>হাতে ফোল্ডার কপি করা যথেষ্ট নয়:</b> আপনার কেস, ছবি ও অ্যাকাউন্ট সাথে যাবে না। <b>“MAD AI কপি করুন”</b> বোতামটি চাপুন, তাহলে সব ডেটা সহ কপি হবে।
<small>Copying the folder by hand is not enough: your cases, photos and accounts stay behind. Press “Copy MAD AI”: it copies everything, with all data.</small></p>
<a href="{e(copy_page)}">💾 এখন কপি করুন (Copy MAD AI now)</a><button type="button">বুঝেছি, পরে (OK, later)</button>
<p><small>বোতামটি এই পাতার নিচের দিকে সবসময় আছে। (The button is always further down on this page.)</small></p></dialog>
<script>
// Once per version. A browser that keeps nothing for this page shows it at every start.
const note = document.getElementById("copynote"), key = "madai_copy_{e(app_version())}";
let seen = null; try {{ seen = localStorage.getItem(key); }} catch (e) {{}}
if (!seen) note.showModal();
const keep = () => {{ try {{ localStorage.setItem(key, "1"); }} catch (e) {{}} }};
note.onclose = keep;  // also closed with Esc
note.querySelector("button").onclick = note.querySelector("a").onclick = () => {{ keep(); note.close(); }};
</script>"""
        add = f"""<a style="display:inline-block;background:#fff;color:#12355b;padding:8px 14px;border-radius:8px;font-weight:700;text-decoration:none" href="{e(copy_page)}">💾 MAD AI কপি করুন (Copy MAD AI)</a> USB ডিস্কে বা অন্য কম্পিউটারের জন্য, সব ডেটা সহ।</li>
<li>""" + add
    page = ROOT / "data" / "demo_link.html"
    page.parent.mkdir(exist_ok=True)
    page.write_text(f"""<!DOCTYPE html><html lang="bn"><meta charset="utf-8">
<meta name="viewport" content="width=device-width"><title>MAD AI demo link</title>
<style>body{{font:18px/1.5 "Nirmala UI","Noto Sans Bengali",system-ui,sans-serif;margin:0;background:#12355b;color:#fff}}
main{{max-width:760px;margin:0 auto;padding:28px 20px;text-align:center}}h1{{margin:0 0 8px;font-size:34px}}
.qr{{background:#fff;display:inline-block;padding:18px;border-radius:16px;margin:16px 0}}.qr svg{{width:320px;height:320px}}
.link{{font-size:22px;word-break:break-all;background:#0d2846;padding:10px 14px;border-radius:10px}}
.code{{font-size:30px;font-weight:700;letter-spacing:2px;background:#fff;color:#12355b;padding:4px 16px;border-radius:10px}}
.first{{background:#ffe9c7;color:#1d232a;border-radius:12px;padding:14px;margin:16px 0}}.first .code{{line-height:1.7}}
ul{{text-align:left;max-width:560px;margin:20px auto}}
dialog{{border:0;border-radius:16px;max-width:520px;padding:22px;color:#1d232a;text-align:left;border-top:10px solid #ef6c00}}dialog::backdrop{{background:#000a}}
dialog h2{{margin:0 0 10px;font-size:24px}}dialog small{{display:block;color:#5d6974;font-size:15px;font-weight:400}}
dialog a,dialog button{{display:block;width:100%;box-sizing:border-box;font:inherit;font-weight:700;text-align:center;border:0;border-radius:10px;padding:12px;margin-top:10px;cursor:pointer;text-decoration:none}}
dialog a{{background:#1565c0;color:#fff}}dialog button{{background:#e2e7ec;color:#1d232a}}</style>
<main><h1>MAD AI ডেমো চালু আছে</h1>
{f'<p style="margin:0 0 8px;opacity:.8">ভার্সন (Version) {e(app_version())}</p>' if app_version() else ""}
<p>ফোনের ক্যামেরা দিয়ে QR কোড স্ক্যান করুন, অথবা লিংকটি খুলুন।</p>
<div class="qr">{svg}</div>
<p class="link">{e(link)}</p>
{older}
{first}
<ul><li>এই ল্যাপটপ চালু ও ইন্টারনেটে যুক্ত রাখুন। কালো (MAD AI) জানালা বন্ধ করলে অ্যাপ বন্ধ হয়ে যাবে।</li>
<li>{"লিংক ও QR কোড স্থায়ী: প্রতিবার একই থাকে। সবাই নিজের অ্যাকাউন্ট দিয়ে লগইন করেন।" if permanent else "প্রতিবার চালু করলে নতুন লিংক ও QR কোড হয়। টেকনিশিয়ানদের নতুন লিংক পাঠান।"}</li>
<li><a style="display:inline-block;background:#fff;color:#12355b;padding:8px 14px;border-radius:8px;font-weight:700;text-decoration:none" href="{e(LOCAL)}/admin/export.zip">📦 ডেটা এক্সপোর্ট করুন (Export data)</a> এক ফাইলে সব কেস ও মতামত; ফাইলটি MAD AI টিমকে পাঠান।</li>
<li>{add}নতুন ইউজার অনুমোদন, কেস ও মতামত: Admin হিসেবে লগইন করে <a style="color:#fff" href="{e(LOCAL)}/">অ্যাপের</a> ⋮ মেনু → ⭐ অ্যাডমিন। (এক্সপোর্টের জন্যও আগে লগইন করুন।)</li></ul>{notice}</main></html>
""", encoding="utf-8")
    return page


def port_free(port):
    """True when nothing on this laptop holds the port (another program, or a stuck old one)."""
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        if os.name != "nt":  # as the server does: connections of a just-stopped run do not block it
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            sock.bind(("127.0.0.1", port))
            return True
        except OSError:
            return False


def reachable(url, timeout=5):
    try:
        with urllib.request.urlopen(url + "/api/config", timeout=timeout) as r:
            return r.status == 200
    except OSError:
        return False


# ---------- main ----------

def main():
    ensure_venv()
    os.chdir(ROOT)
    settings = check_settings()

    global PORT, LOCAL
    if reachable(LOCAL, 2):
        stop(f"MAD AI is already running on port {PORT}. Close the other MAD AI window first.",
             "আরেকটি MAD AI জানালা খোলা আছে। আগে সেটি বন্ধ করুন।")
    # Port 8000 can be taken by another program on the laptop: use the next free port instead of
    # stopping (seen on a client-style laptop, 15 Dec: "only one usage of each socket address").
    if not port_free(PORT):
        free = next((p for p in range(PORT + 1, PORT + 50) if port_free(p)), None)
        if free is None:
            stop(f"Ports {PORT}-{PORT + 49} are all in use. Restart the laptop and try again.",
                 "সব port ব্যস্ত। ল্যাপটপ restart করে আবার চেষ্টা করুন।")
        say(f"Port {PORT} is used by another program: using port {free}.",
            f"Port {PORT} অন্য প্রোগ্রাম ব্যবহার করছে: port {free} ব্যবহার হবে।")
        PORT, LOCAL = free, f"http://127.0.0.1:{free}"
    data = data_folder(settings)
    import old_version
    import portable
    if settings.get("PRACTICE") != "1" and old_version.is_new(data):
        old_version.ask(ROOT, data, say)
    old_version.backup_before_update(ROOT, data)
    say("Starting MAD AI...", "MAD AI চালু হচ্ছে...")
    server = subprocess.Popen([sys.executable, "-m", "uvicorn", "app.main:app",
                               "--host", "127.0.0.1", "--port", str(PORT), "--log-level", "warning"])
    processes = [server]  # everything started here; all stopped when this window closes
    public_url = data / "public_url.txt"
    public_url.unlink(missing_ok=True)  # the link of a run that did not end normally
    try:
        for _ in range(60):
            if reachable(LOCAL, 2) or server.poll() is not None:
                break
            time.sleep(0.5)
        if server.poll() is not None or not reachable(LOCAL, 2):
            stop("The app did not start (see the messages above).", "অ্যাপ চালু হয়নি।")

        say("Opening the phone link (up to a minute)...", "ফোনের লিংক তৈরি হচ্ছে (এক মিনিট পর্যন্ত)...")
        link, permanent = None, False
        if (settings.get("DEMO_LINK") or "tailscale").strip().lower() != "cloudflare":
            try:
                link = start_tailscale(PORT, processes, settings)
                permanent = bool(link)
            except Exception as e:  # any Tailscale problem: the backup link still lets phones in
                say(f"The permanent link (Tailscale) did not work: {e}",
                    "স্থায়ী লিংক (Tailscale) কাজ করেনি।")
        if not link:
            say("Using a temporary Cloudflare link instead (it changes on every start).",
                "এর বদলে অস্থায়ী Cloudflare লিংক (প্রতিবার বদলায়)।")
            link = start_cloudflare(PORT, processes)
        if not link:
            stop("Could not create the link. Check the internet, then start again.",
                 "লিংক তৈরি হয়নি। ইন্টারনেট দেখে আবার চালু করুন।")
        # Only say "ready" when the link really answers (16 Dec: a Cloudflare link said ready but
        # was never published). A brand-new Tailscale link can take a few minutes the first time.
        deadline = time.time() + (120 if permanent else 90)
        while time.time() < deadline and not reachable(link):
            time.sleep(3)
        works = reachable(link)
        public_url.write_text(link, encoding="utf-8")  # for links in emails and Google login (app/accounts.py)

        keep_awake()
        make_desktop_shortcut()
        practice = settings.get("PRACTICE") == "1"
        page = write_link_page(link, first_admin(settings), permanent, old_version.is_new(data),
                               "" if practice else old_version.merge_page(ROOT, data, say),
                               "" if practice else portable.copy_page(ROOT, data, say))
        webbrowser.open(page.as_uri())
        say("=" * 60 + f"\nMAD AI {app_version()} is ready. Phone link ({'permanent' if permanent else 'changes on every start'}):\n\n"
            f"    {link}\n"
            + ("" if works else "\nThe link does not answer yet: the first time it can take up to 10 minutes.\n")
            + "Keep this window open. Close it to stop MAD AI.\n" + "=" * 60,
            "MAD AI চালু। এই জানালা খোলা রাখুন; বন্ধ করলে অ্যাপ বন্ধ হবে।")
        while all(p.poll() is None for p in processes):
            time.sleep(2)
        stop("MAD AI or the link stopped. Start again.", "অ্যাপ বা লিংক বন্ধ হয়ে গেছে। আবার চালু করুন।")
    except KeyboardInterrupt:
        say("Stopping...", "বন্ধ হচ্ছে...")
    finally:
        public_url.unlink(missing_ok=True)
        for p in reversed(processes):
            if p.poll() is None:
                p.terminate()


if __name__ == "__main__":
    main()
