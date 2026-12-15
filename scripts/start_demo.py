"""One-click demo: start MAD AI on this laptop and give phones a secure link.

Started by START_DEMO.bat (Windows: double-click it). What it does:
1. First time only: makes the .venv folder and installs the packages (1-3 minutes).
2. Checks .env: asks for the Anthropic API key only if it is missing (the client package from
   scripts/make_client_zip.py already has it), and makes an ACCESS_CODE and ADMIN_CODE if empty
   (the link is public, so the code stops strangers from using the API credit).
3. Starts the app on this laptop only (127.0.0.1:8000).
4. Starts a Cloudflare Quick Tunnel: a free https link such as https://xyz.trycloudflare.com
   that works on any phone, on Wi-Fi or mobile data. No Cloudflare account needed. The
   cloudflared program is downloaded once into tools/ from Cloudflare's GitHub releases.
5. Opens a page with the link, a QR code to scan and the access code.
Closing the window stops everything. The link changes every time it starts.
"""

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


def ensure_venv():
    """Re-run this script inside .venv, creating it and installing packages when needed."""
    if sys.version_info < (3, 11):
        stop("Python 3.11 or newer is needed. Install it from python.org and try again.",
             "Python 3.11 বা নতুন লাগবে। python.org থেকে ইনস্টল করে আবার চালান।")
    py = venv_python()
    marker = VENV / "requirements.done"
    req = (ROOT / "requirements.txt").read_text()
    if not py.exists() or not marker.exists() or marker.read_text() != req:
        say("Installing MAD AI (first time, 1-3 minutes)...",
            "MAD AI ইনস্টল হচ্ছে (প্রথমবার, ১-৩ মিনিট)...")
        if not py.exists():
            subprocess.run([sys.executable, "-m", "venv", str(VENV)], check=True)
        subprocess.run([str(py), "-m", "pip", "install", "-q", "--disable-pip-version-check",
                        "-r", str(ROOT / "requirements.txt")], check=True)
        marker.write_text(req)
    if Path(sys.prefix).resolve() != VENV.resolve():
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
    import secrets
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
    # The link is public, so technicians need a code; made automatically if not chosen.
    if not (values.get("ACCESS_CODE") or "").strip():
        set_env_value(env, "ACCESS_CODE", str(secrets.randbelow(900000) + 100000))
    if not (values.get("ADMIN_CODE") or "").strip():
        set_env_value(env, "ADMIN_CODE", secrets.token_hex(4))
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
    """Windows: put a "MAD AI Demo" shortcut on the desktop (once), for later starts."""
    if os.name != "nt":
        return
    ps = ("$d = [Environment]::GetFolderPath('Desktop'); $p = Join-Path $d 'MAD AI Demo.lnk'; "
          "if (-not (Test-Path $p)) { $s = (New-Object -ComObject WScript.Shell).CreateShortcut($p); "
          f"$s.TargetPath = '{ROOT / 'START_DEMO.bat'}'; $s.WorkingDirectory = '{ROOT}'; $s.Save() }}")
    subprocess.run(["powershell", "-NoProfile", "-Command", ps], capture_output=True)


# ---------- 4. keep the laptop awake while the demo runs ----------

def keep_awake():
    if os.name == "nt":
        import ctypes  # ES_CONTINUOUS | ES_SYSTEM_REQUIRED: no sleep while this window is open
        ctypes.windll.kernel32.SetThreadExecutionState(0x80000000 | 0x00000001)
    elif platform.system() == "Darwin":
        subprocess.Popen(["caffeinate", "-i", "-w", str(os.getpid())])


# ---------- 5. the page with the link and QR code ----------

def write_link_page(link, access_code, admin_code):
    import html
    import qrcode
    import qrcode.image.svg
    svg = qrcode.make(link, image_factory=qrcode.image.svg.SvgPathImage, box_size=12).to_string(
        encoding="unicode")
    e = html.escape
    page = ROOT / "data" / "demo_link.html"
    page.parent.mkdir(exist_ok=True)
    page.write_text(f"""<!DOCTYPE html><html lang="bn"><meta charset="utf-8">
<meta name="viewport" content="width=device-width"><title>MAD AI demo link</title>
<style>body{{font:18px/1.5 "Nirmala UI","Noto Sans Bengali",system-ui,sans-serif;margin:0;background:#12355b;color:#fff}}
main{{max-width:760px;margin:0 auto;padding:28px 20px;text-align:center}}h1{{margin:0 0 8px;font-size:34px}}
.qr{{background:#fff;display:inline-block;padding:18px;border-radius:16px;margin:16px 0}}.qr svg{{width:320px;height:320px}}
.link{{font-size:22px;word-break:break-all;background:#0d2846;padding:10px 14px;border-radius:10px}}
.code{{font-size:30px;font-weight:700;letter-spacing:2px;background:#fff;color:#12355b;padding:4px 16px;border-radius:10px}}
ul{{text-align:left;max-width:560px;margin:20px auto}}</style>
<main><h1>MAD AI ডেমো চালু আছে</h1>
<p>ফোনের ক্যামেরা দিয়ে QR কোড স্ক্যান করুন, অথবা লিংকটি খুলুন।</p>
<div class="qr">{svg}</div>
<p class="link">{e(link)}</p>
<p>অ্যাক্সেস কোড (Access code): <span class="code">{e(access_code)}</span></p>
<ul><li>এই ল্যাপটপ চালু ও ইন্টারনেটে যুক্ত রাখুন। কালো (MAD AI) জানালা বন্ধ করলে অ্যাপ বন্ধ হয়ে যাবে।</li>
<li>প্রতিবার চালু করলে নতুন লিংক ও QR কোড হয়। টেকনিশিয়ানদের নতুনটি পাঠান।</li>
<li><a style="display:inline-block;background:#fff;color:#12355b;padding:8px 14px;border-radius:8px;font-weight:700;text-decoration:none" href="{e(LOCAL)}/admin/export.zip?code={e(admin_code)}">📦 ডেটা এক্সপোর্ট করুন (Export data)</a> এক ফাইলে সব কেস ও মতামত; ফাইলটি MAD AI টিমকে পাঠান।</li>
<li>কেস ও মতামত দেখতে (শুধু এই ল্যাপটপে): <a style="color:#fff" href="{e(LOCAL)}/admin?code={e(admin_code)}">{e(LOCAL)}/admin?code={e(admin_code)}</a></li></ul></main></html>
""", encoding="utf-8")
    return page


def port_free(port):
    """True when nothing on this laptop holds the port (another program, or a stuck old one)."""
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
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
    cloudflared = get_cloudflared()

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
    say("Starting MAD AI...", "MAD AI চালু হচ্ছে...")
    server = subprocess.Popen([sys.executable, "-m", "uvicorn", "app.main:app",
                               "--host", "127.0.0.1", "--port", str(PORT), "--log-level", "warning"])
    tunnel = None
    try:
        for _ in range(60):
            if reachable(LOCAL, 2) or server.poll() is not None:
                break
            time.sleep(0.5)
        if server.poll() is not None or not reachable(LOCAL, 2):
            stop("The app did not start (see the messages above).", "অ্যাপ চালু হয়নি।")

        say("Opening the secure link (up to a minute)...", "নিরাপদ লিংক তৈরি হচ্ছে (এক মিনিট পর্যন্ত)...")
        tunnel = subprocess.Popen([cloudflared, "tunnel", "--no-autoupdate", "--url", LOCAL],
                                  stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                                  encoding="utf-8", errors="replace")
        found = {}

        def read_output():  # keep reading, or cloudflared blocks when the pipe fills up
            for line in tunnel.stdout:
                m = re.search(r"https://[a-z0-9-]+\.trycloudflare\.com", line)
                if m and "link" not in found:
                    found["link"] = m.group(0)
        threading.Thread(target=read_output, daemon=True).start()

        deadline = time.time() + 90
        while "link" not in found and time.time() < deadline and tunnel.poll() is None:
            time.sleep(0.5)
        link = found.get("link")
        if not link:
            stop("Could not create the link. Check the internet, then start again.",
                 "লিংক তৈরি হয়নি। ইন্টারনেট দেখে আবার চালু করুন।")
        while time.time() < deadline and not reachable(link):  # new links take a few seconds
            time.sleep(2)

        keep_awake()
        make_desktop_shortcut()
        page = write_link_page(link, settings.get("ACCESS_CODE", ""), settings.get("ADMIN_CODE", ""))
        webbrowser.open(page.as_uri())
        say("=" * 60 + f"\nMAD AI is ready. Phone link:\n\n    {link}\n\n"
            f"Access code: {settings.get('ACCESS_CODE')}\n"
            "Keep this window open. Close it to stop MAD AI.\n" + "=" * 60,
            "MAD AI চালু। এই জানালা খোলা রাখুন; বন্ধ করলে অ্যাপ বন্ধ হবে।")
        while server.poll() is None and tunnel.poll() is None:
            time.sleep(2)
        stop("MAD AI or the link stopped. Start again.", "অ্যাপ বা লিংক বন্ধ হয়ে গেছে। আবার চালু করুন।")
    except KeyboardInterrupt:
        say("Stopping...", "বন্ধ হচ্ছে...")
    finally:
        for p in (tunnel, server):
            if p and p.poll() is None:
                p.terminate()


if __name__ == "__main__":
    main()
