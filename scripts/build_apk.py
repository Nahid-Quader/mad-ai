"""Build the Android app, the file to send to phones: ../mad-ai.apk for this computer, or with an address
or "ask" ../mad-ai-client_<version>.apk for a client. The version comes from the file VERSION.

Usage (from the mad-ai folder):   python3 scripts/build_apk.py [https://address-of-mad-ai]

Without an address it takes the link of this computer (written by scripts/start_demo.py). With
"ask" the app has no address inside and asks for it at the first start. The address can always be
changed in the app (menu ⋮).

The first run makes the signing key in data/android/. KEEP A COPY of that folder in a safe place:
phones accept an update only when it is signed with the same key. Never send it to anyone.

Needs Java and Google's Android tools in ~/Android (how: android/README.md).
"""

import json
import os
import re
import secrets
import shutil
import subprocess
import sys
import time
from pathlib import Path

from make_client_zip import file_version

ROOT = Path(__file__).resolve().parent.parent
VERSION = (ROOT / "VERSION").read_text(encoding="utf-8").strip()
OUT = ROOT.parent / (f"mad-ai-client_{file_version(VERSION)}.apk" if len(sys.argv) > 1 else "mad-ai.apk")
TOOLS = Path.home() / "Android"
KEYS = ROOT / "data" / "android"


def server_address():
    if len(sys.argv) > 1:
        given = sys.argv[1].rstrip("/")
        if given == "ask":
            return ""
    else:
        page = ROOT / "data" / "demo_link.html"
        found = re.search(r"https://[\w.-]+\.ts\.net", page.read_text(encoding="utf-8")) if page.exists() else None
        given = found.group() if found else ""
        if not given:
            print("No link found (scripts/start_demo.py writes it): the app will ask for the address.")
            return ""
    if not re.fullmatch(r"https://[A-Za-z0-9.-]+(:\d+)?", given):
        sys.exit(f"Not a valid address: {given} (it looks like https://name.ts.net). Nothing built.")
    return given


def signing_key(env):
    store, password = KEYS / "madai.keystore", KEYS / "password.txt"
    if not store.exists():
        KEYS.mkdir(parents=True, exist_ok=True)
        KEYS.chmod(0o700)
        password.touch(mode=0o600)
        password.write_text(secrets.token_urlsafe(24))
        subprocess.run([Path(env["JAVA_HOME"]) / "bin" / "keytool", "-genkeypair", "-keystore", store, "-alias", "madai",
                        "-keyalg", "RSA", "-keysize", "3072", "-validity", "18000", "-dname", "CN=MAD AI",
                        "-storepass:env", "MADAI_KEY_PASSWORD"], check=True, stderr=subprocess.DEVNULL,
                       env={**env, "MADAI_KEY_PASSWORD": password.read_text()})
        store.chmod(0o600)
        print(f"New signing key in {KEYS}: keep a copy of this folder in a safe place.")
    return {"MADAI_KEYSTORE": str(store), "MADAI_KEY_PASSWORD": password.read_text()}


def write_assetlinks(env):
    """static/assetlinks.json: the server tells Android that this app may open its links (emails)."""
    listing = subprocess.run([Path(env["JAVA_HOME"]) / "bin" / "keytool", "-list", "-v", "-keystore", env["MADAI_KEYSTORE"],
                              "-storepass:env", "MADAI_KEY_PASSWORD"], check=True, capture_output=True, text=True, env=env).stdout
    fingerprint = re.search(r"SHA256: ([0-9A-F:]{95})", listing).group(1)  # public, not a secret
    (ROOT / "static" / "assetlinks.json").write_text(json.dumps([{
        "relation": ["delegate_permission/common.handle_all_urls"],
        "target": {"namespace": "android_app", "package_name": "com.madai.diagnostics",
                   "sha256_cert_fingerprints": [fingerprint]}}], indent=1) + "\n", encoding="utf-8")


def main():
    env = {**os.environ, "JAVA_HOME": os.environ.get("JAVA_HOME", str(TOOLS / "jdk")),
           "ANDROID_HOME": os.environ.get("ANDROID_HOME", str(TOOLS / "sdk"))}
    for tool in ("JAVA_HOME", "ANDROID_HOME"):
        if not Path(env[tool]).is_dir():
            sys.exit(f"Not found: {env[tool]}. How to install the tools: android/README.md")
    server = server_address()
    env.update(signing_key(env))
    write_assetlinks(env)
    # The number Android compares: always higher than in the last build.
    subprocess.run(["./gradlew", "-q", "--console=plain", "assembleRelease", f"-Pserver={server}",
                    f"-PappVersionName={VERSION}", f"-PappVersionCode={int(time.time() // 60)}"],
                   cwd=ROOT / "android", env=env, check=True)
    shutil.copy(ROOT / "android/app/build/outputs/apk/release/app-release.apk", OUT)
    print(f"Done: {OUT} ({OUT.stat().st_size / 1_000_000:.1f} MB), version {VERSION}, "
          f"address: {server or 'asked at the first start'}")
    if server:
        print("MAD AI must be running while the app is installed: then links in emails open in the app.")


if __name__ == "__main__":
    main()
