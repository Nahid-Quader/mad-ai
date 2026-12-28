"""Check accounts, emails, the Google / Microsoft / Facebook logins, the language setting and number
reading: free (fake AI answers, fake mail and Google servers on this computer), throw-away database.

Usage: .venv/bin/python scripts/test_accounts.py      (about 30 seconds; prints OK or what failed)
"""

import http.cookiejar
import http.server
import io
import json
import os
import re
import socket
import socketserver
import sqlite3
import subprocess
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
failed = []


def check(what, ok, got=""):
    print(("  ok    " if ok else "  FAILED  ") + what + ("" if ok else f"   got: {str(got)[:300]}"))
    if not ok:
        failed.append(what)


def engine_attempts(db_file, case):
    """The solutions that did not work since the last new error."""
    n = 0
    with sqlite3.connect(db_file) as con:
        for (text,) in con.execute("SELECT text FROM evidence WHERE case_id = ? AND kind = 'result' ORDER BY id", (case,)):
            n = 0 if text == "new_error" else n + (text == "not_solved")
    return n


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a):
        return None


class Phone:
    """One phone: its own cookies."""

    def __init__(self, base):
        self.base = base
        self.jar = http.cookiejar.CookieJar()
        self.open = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(self.jar), NoRedirect).open

    def __call__(self, method, path, body=None, form=None, headers=None):
        data, headers = None, dict(headers or {})
        if body is not None:
            data, headers["Content-Type"] = json.dumps(body).encode(), "application/json"
        elif form is not None:
            data = urllib.parse.urlencode(form).encode()
        elif method == "POST":
            data = b""
        try:
            r = self.open(urllib.request.Request(self.base + path, data=data, headers=headers, method=method), timeout=60)
        except urllib.error.HTTPError as e:
            r = e
        raw = r.read()
        try:
            return r.status, json.loads(raw)
        except ValueError:
            return r.status, raw

    def english(self, on=True):
        self.jar.set_cookie(http.cookiejar.Cookie(0, "madai_lang", "en" if on else "bn", None, False, "127.0.0.1", True,
                                                  False, "/", True, False, None, False, None, None, {}))
        return self

    def location(self, path):
        """Where a page sends the browser."""
        try:
            return self.open(self.base + path).headers.get("Location")
        except urllib.error.HTTPError as e:
            return e.headers.get("Location")

    def login(self, login, password):
        return self("POST", "/api/login", {"login": login, "password": password})


# ---------- Fake mail server and fake Google, on this computer ----------

mails = []  # (to, whole text)
buttons = []  # the links behind the buttons of each email


class FakeMail(socketserver.StreamRequestHandler):
    def handle(self):
        say = lambda line: self.wfile.write(line.encode() + b"\r\n")
        say("220 test")
        to = ""
        while line := self.rfile.readline().decode().strip():
            word = line.upper()
            if word.startswith("RCPT"):
                to = re.search(r"<(.+?)>", line).group(1)
            if word == "DATA":
                say("354 go")
                data = b""
                while (part := self.rfile.readline()) != b".\r\n":
                    data += part
                import email
                import email.policy
                m = email.message_from_bytes(data, policy=email.policy.default)
                mails.append((to, m["Subject"] + "\n" + m.get_body(("plain",)).get_content()))
                buttons.append(re.findall(r'<a href="([^"]+)"', m.get_body(("html",)).get_content()))
            if word.startswith("EHLO"):
                self.wfile.write(b"250-test\r\n")
                say("250 AUTH PLAIN")
                continue
            if word.startswith("AUTH"):
                import base64
                good = base64.b64decode(line.split()[-1]).endswith(b"\0right-password")
                say("235 ok" if good else "535 wrong")
                continue
            say("221 bye" if word == "QUIT" else "250 ok")
            if word == "QUIT":
                return


person = {}  # who the fake Google / Microsoft says is logging in


class FakeGoogle(http.server.BaseHTTPRequestHandler):
    def answer(self, data):
        self.send_response(200)
        self.end_headers()
        self.wfile.write(json.dumps(data).encode())

    def do_POST(self):
        self.rfile.read(int(self.headers["Content-Length"]))
        self.answer({"access_token": "x"})

    def do_GET(self):
        self.answer(person)

    def log_message(self, *a):
        pass


def background(server):
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server.server_address[1]


def mail_to(address, kind):
    """The newest link of this kind sent to an address (waits: some mails are sent in the background)."""
    for _ in range(50):
        for to, text in reversed(mails):
            if to == address and (m := re.search(rf"#{kind}=([\w-]+)", text)):
                return m.group(1)
        time.sleep(0.1)
    return ""


START = """
import sys, uvicorn
from app import social
for p in social.PROVIDERS.values():
    p["token"] = p["user"] = "http://127.0.0.1:%s/" % sys.argv[2]
uvicorn.run("app.main:app", port=int(sys.argv[1]), log_level="warning")
"""


def with_server(tests, google_port, **settings):
    tmp = Path(tempfile.mkdtemp(prefix="madai-accounts-"))
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    base = f"http://127.0.0.1:{port}"
    # Empty values also switch off what the real .env has (no real emails from a test).
    off = dict.fromkeys(("PUBLIC_URL", "SMTP_HOST", "SMTP_USER", "SMTP_PASSWORD", "SMTP_FROM", "GOOGLE_CLIENT_ID",
                         "MICROSOFT_CLIENT_ID", "META_APP_ID"), "")
    env = dict(os.environ, **off, DATA_DIR=str(tmp), MOCK_AI="1", PRACTICE="0") | settings
    server = subprocess.Popen([sys.executable, "-c", START, str(port), str(google_port)], cwd=ROOT, env=env)
    try:
        nobody = Phone(base)
        for _ in range(100):
            try:
                nobody("GET", "/api/config")
                break
            except OSError:
                time.sleep(0.2)
        tests(base, tmp, nobody.english())
    finally:
        server.terminate()
        server.wait()


def main():
    numbers()
    mail_port = background(socketserver.ThreadingTCPServer(("127.0.0.1", 0), FakeMail))
    google_port = background(http.server.ThreadingHTTPServer(("127.0.0.1", 0), FakeGoogle))
    with_server(run, google_port)
    with_server(lambda *a: run_setup(*a, mail_port), google_port)
    with_server(run_mail, google_port, SMTP_HOST="127.0.0.1", SMTP_PORT=str(mail_port), SMTP_FROM="madai@example.com",
                GOOGLE_CLIENT_ID="g", GOOGLE_CLIENT_SECRET="g", MICROSOFT_CLIENT_ID="m", MICROSOFT_CLIENT_SECRET="m")
    print(f"\n{len(failed)} FAILED: " + "; ".join(failed) if failed else "\nOK: all checks passed.")
    sys.exit(bool(failed))


def numbers():
    print("Reading numbers")
    sys.path.insert(0, str(ROOT))
    from app.i18n import number
    for text, want in {"230": 230, "২৩০": 230, "২৩০ ভোল্ট": 230, "২৩০.৫": 230.5, "9,5": 9.5, "1,500": 1500, "১,০০,০০০": 100000,
                       "-১২": -12, "٢٣٠": 230, "voltage 24 V": 24, "": None, "ভোল্ট": None, "220 or 230": None, "nan": None,
                       "inf": None}.items():
        check(f"{text!r} is {want}", number(text) == want, number(text))


def run_setup(base, tmp, nobody, mail_port):
    print("Email setup page")
    admin = Phone(base).english()
    admin.login(*(tmp / "first_admin_password.txt").read_text().split())
    admin("POST", "/api/password", {"email": "boss@example.com", "new": "admin-secret-1"})
    page = lambda path="", **form: admin("POST", "/admin/email" + path, form=form)[1].decode()
    ready = lambda: nobody("GET", "/api/config")[1]["mail"]
    check("off at first, and the users page says so", not ready() and "Email is not set up" in admin("GET", "/admin/users")[1].decode())
    check("the page opens in English", not re.search("[\u0980-\u09ff]", admin("GET", "/admin/email")[1].decode()))
    check("a normal Gmail password is refused before sending", "exactly 16" in page(address="x@gmail.com", password="my-password"))
    ours = {"address": "madai@example.com", "host": "127.0.0.1", "port": str(mail_port)}
    check("a wrong password is explained and not saved", "app password is wrong" in page(**ours, password="wrong") and not ready())
    check("no connection is explained", "No connection" in page(**(ours | {"port": "1"}), password="right-password") and not ready())
    got = page(**ours, password="right-password")
    check("the right one is saved after the test email", "A test email was sent to boss@example.com" in got and ready())
    check("the test email came", any(to == "boss@example.com" and "test email" in x for to, x in mails))
    check("the password is never shown again", "right-password" not in got + admin("GET", "/admin/email")[1].decode() + admin("GET", "/admin/log")[1].decode())
    check("only the computer's user can read the file", (tmp / "email_settings.json").stat().st_mode & 0o077 == 0 or os.name == "nt")
    page(**ours, password="wrong")
    check("a later mistake keeps the working one", ready() and "Email is on" in admin("GET", "/admin/email")[1].decode())
    r = nobody("POST", "/api/register", {"name": "Karim", "email": "setup@example.com", "password": "technician-1"})
    check("sign-up sends the link at once, without a restart", r == (200, {"next": "verify"}) and bool(mail_to("setup@example.com", "verify")))
    with zipfile.ZipFile(io.BytesIO(admin("GET", "/admin/export.zip")[1])) as z:
        check("the export does not have the mail password", all(b"right-password" not in z.read(n) for n in z.namelist()))
    news = admin("GET", "/api/whats-new")[1]
    check("the admin gets the list of this version's changes, in English here", news["version"] == (ROOT / "VERSION").read_text().strip()
          and len(news["changes"]) > 2 and "by hand" in news["notice"]["title"], news)
    check("nobody waits yet", admin("GET", "/api/me")[1]["waiting"] == 0)
    nobody("POST", "/api/verify", {"token": mail_to("setup@example.com", "verify")})
    check("the admin's number counts who waits", admin("GET", "/api/me")[1]["waiting"] == 1)
    page("/remove")
    check("switching off", not ready())


def run_mail(base, tmp, nobody):
    database = lambda q, *a: sqlite3.connect(tmp / "mad_ai.sqlite3").execute(q, a).fetchall()
    status_of = lambda email: database("SELECT status, email_verified, password_hash != '' FROM users WHERE login = ?", email)[0]
    print("Email links")
    admin = Phone(base).english()
    admin.login(*(tmp / "first_admin_password.txt").read_text().split())
    admin("POST", "/api/password", {"email": "boss@example.com", "new": "admin-secret-1"})
    check("the admin's address gets a link too", bool(mail_to("boss@example.com", "verify")))
    reg = lambda email, pw="technician-1": nobody("POST", "/api/register", {"name": "Karim", "email": email, "password": pw})
    check("after sign-up: check your email", reg("karim@example.com") == (200, {"next": "verify"}))
    a = Phone(base).english()
    check("no login before the email is confirmed", a.login("karim@example.com", "technician-1")[0] == 403)
    token = mail_to("karim@example.com", "verify")
    check("a wrong link does nothing", nobody("POST", "/api/verify", {"token": token[:-1]})[0] == 400)
    got = nobody("POST", "/api/verify", {"token": token})
    check("the email has a button with the same link", any("/#verify=" in x for b in buttons for x in b), buttons)
    check("the link confirms the address, then the admin decides", got == (200, {"status": "new"}), got)
    check("a link works once", nobody("POST", "/api/verify", {"token": token})[0] == 400)
    time.sleep(0.5)
    check("the admin gets an email", any(to == "boss@example.com" and "karim@example.com" in x for to, x in mails))
    uid = database("SELECT id FROM users WHERE login = 'karim@example.com'")[0][0]
    admin("POST", f"/admin/users/{uid}/activate")
    check("login after approval", a.login("karim@example.com", "technician-1")[0] == 200)
    reg("late@example.com", "stranger-pass")
    first = mail_to("late@example.com", "verify")
    reg("late@example.com", "owner-pass-1")
    check("somebody else's earlier sign-up does not count", nobody("POST", "/api/verify", {"token": first})[0] == 400)
    reg("wrong@example.com")
    uid = database("SELECT id FROM users WHERE login = 'wrong@example.com'")[0][0]
    status = lambda: database(f"SELECT status FROM users WHERE id = {uid}")[0][0]
    time.sleep(0.5)
    check("the admin gets no email before that", not any(to == "boss@example.com" and "wrong@example.com" in x for to, x in mails))
    check("and cannot approve", admin("POST", f"/admin/users/{uid}/activate")[0] == 400 and status() == "unverified")
    check("no Approve button on the page", f"/admin/users/{uid}/activate" not in str(admin("GET", "/admin/users")[1]))
    admin("POST", f"/admin/users/{uid}/suspend")
    check("nor by rejecting and switching on", admin("POST", f"/admin/users/{uid}/activate")[0] == 400 and status() == "suspended")
    mails.clear()
    admin("POST", f"/admin/users/{uid}/resend")
    check("the link can be sent again", status() == "unverified" and bool(mail_to("wrong@example.com", "verify")))

    print("Forgotten password")
    nobody("POST", "/api/forgot", {"email": "Karim@example.com"})
    token = mail_to("karim@example.com", "reset")
    check("a reset link is not a confirm link", nobody("POST", "/api/verify", {"token": token})[0] == 400)
    check("an easy password is refused, the link stays good", nobody("POST", "/api/reset", {"token": token, "new": "12345678"})[0] == 400)
    check("new password with the link", nobody("POST", "/api/reset", {"token": token, "new": "technician-2"}) == (200, {"status": "active"}))
    check("the phone was logged out; only the new password works",
          (a("GET", "/api/me")[0], a.login("karim@example.com", "technician-1")[0], a.login("karim@example.com", "technician-2")[0])
          == (401, 400, 200))

    print("Continue with Google / Microsoft")
    check("only the set-up buttons show", [p["id"] for p in nobody("GET", "/api/config")[1]["providers"]] == ["google", "microsoft"])
    check("Facebook without keys: back to the login page", nobody.location("/auth/meta") == "/#msg=social-failed")

    def social(who, provider="google", phone=None):
        person.clear()
        person.update(who)
        phone = phone or Phone(base)
        to = phone.location(f"/auth/{provider}")
        state = urllib.parse.parse_qs(urllib.parse.urlsplit(to).query)["state"][0]
        return phone.location(f"/auth/{provider}/callback?code=1&state={state}"), phone

    check("an answer nobody asked for is refused", nobody.location("/auth/google/callback?code=1&state=x") == "/#msg=social-failed")
    new = {"sub": "1", "email": "New@example.com", "email_verified": True, "name": "New Person"}
    check("new person: waits for the admin", social(new)[0] == "/#msg=waiting" and status_of("new@example.com") == ("new", 1, 0))
    check("no password opens it", Phone(base).login("new@example.com", "")[0] == 400)
    uid = database("SELECT id FROM users WHERE login = 'new@example.com'")[0][0]
    admin("POST", f"/admin/users/{uid}/activate")
    to, phone = social(new)
    check("after approval: logged in, name from Google", to == "/" and phone("GET", "/api/me")[1]["name"] == "New Person")
    check("can set a password without an old one", phone("POST", "/api/password", {"new": "technician-9"})[0] == 200)
    to, phone = social({"sub": "2", "email": "karim@example.com", "email_verified": True, "name": "K"})
    check("Google opens the account with the same, confirmed email", to == "/" and phone("GET", "/api/me")[1]["name"] == "Karim")
    check("... and its password still works", a.login("karim@example.com", "technician-2")[0] == 200)
    check("Microsoft does not (it does not check addresses)",
          social({"sub": "3", "email": "karim@example.com"}, "microsoft")[0] == "/#msg=exists")
    check("Microsoft, new address: must confirm it by email", social({"sub": "4", "email": "ms@example.com", "name": "M"}, "microsoft")[0]
          == "/#msg=verify" and bool(mail_to("ms@example.com", "verify")))
    reg("victim@example.com", "stranger-pass")
    social({"sub": "5", "email": "victim@example.com", "email_verified": True, "name": "Victim"})
    check("a stranger's password on an unconfirmed address is removed when the owner comes",
          status_of("victim@example.com") == ("new", 1, 0))
    check("no email from the company", social({"sub": "6", "name": "X"}, "microsoft")[0] == "/#msg=no-email")
    page = admin("GET", "/admin/export.zip")[1]
    with zipfile.ZipFile(io.BytesIO(page)) as z:
        z.extract("mad_ai.sqlite3", tmp / "out")
    out = sqlite3.connect(tmp / "out" / "mad_ai.sqlite3")
    check("the export has no accounts, links or identities",
          [out.execute(f"SELECT COUNT(*) FROM {x}").fetchone()[0] for x in ("users", "identities", "email_links")] == [0, 0, 0])


def run(base, tmp, nobody):
    print("Not logged in")
    open_to_all = {"/", "/api/config", "/api/login", "/api/logout", "/api/register", "/api/forgot", "/api/verify", "/api/reset",
                   "/auth/{provider}", "/auth/{provider}/callback"}  # (assetlinks.json is public too, but not in this list)
    leaks = []
    for path, methods in nobody("GET", "/openapi.json")[1]["paths"].items():
        if path in open_to_all:
            continue
        url = re.sub(r"\{[^}]+\}", "1", path)
        for m in methods:
            status = nobody(m.upper(), url)[0]
            if status not in (401, 303):
                leaks.append((m, path, status))
    check("every other address refuses", not leaks, leaks)

    print("First admin")
    login, password = (tmp / "first_admin_password.txt").read_text().split()
    admin = Phone(base).english()
    check("wrong password refused", admin.login("admin", "wrong-password")[0] == 400)
    check("logs in with the password from the file", admin.login("Admin", password)[1].get("must_change") is True)
    check("must change it before anything else", admin("GET", "/api/modules") == (403, {"detail": "password_change_required"}))
    check("no admin page before the change", admin("GET", "/admin/users")[0] == 303)
    check("short password refused", admin("POST", "/api/password", {"new": "short"})[0] == 400)
    check("same password refused", admin("POST", "/api/password", {"new": password})[0] == 400)
    check("the email is needed too", admin("POST", "/api/password", {"new": "admin-secret-1"})[0] == 400)
    check("changed", admin("POST", "/api/password", {"email": "Boss@example.com", "new": "admin-secret-1"})[0] == 200)
    check("the password file is gone", not (tmp / "first_admin_password.txt").exists())
    check("stays logged in, admin page opens", admin("GET", "/admin/users")[0] == 200)

    print("Create account and approval")
    a, b = Phone(base).english(), Phone(base).english()
    reg = lambda email, pw="technician-1", name="Karim", phone="": nobody(
        "POST", "/api/register", {"name": name, "email": email, "password": pw, "phone": phone})
    check("account created, no phone number needed", reg("karim@example.com") == (200, {"next": "approval"}))
    check("same email in capitals refused", reg(" KARIM@Example.com")[0] == 400)
    check("a mobile number is not a login", reg("01712345678")[0] == 400)
    check("a wrong phone number is refused", reg("x@example.com", phone="12ab")[0] == 400)
    check("no login before approval", a.login("karim@example.com", "technician-1")[0] == 403)
    reg("rahim@example.com", name="<b>Rahim</b>", phone="০১৭১২-৩৪৫৬৭৮")
    page = admin("GET", "/admin/users")[1].decode()
    check("names are shown as text, not as page code", "<b>Rahim</b>" not in page and "&lt;b&gt;Rahim" in page)
    check("the admin sees the phone, and that the email was not checked", "01712-345678" in page and "email not checked" in page)
    ids = {login: int(i) for login, i in sqlite3.connect(tmp / "mad_ai.sqlite3").execute("SELECT login, id FROM users")}
    ka, ra = ids["karim@example.com"], ids["rahim@example.com"]
    for i in (ka, ra):
        admin("POST", f"/admin/users/{i}/activate")
    check("login after approval", a.login("karim@example.com", "technician-1")[0] == 200)
    check("second user", b.login("RAHIM@example.com", "technician-1")[0] == 200)
    check("a user gets no list of changes", a("GET", "/api/whats-new") == (200, {"changes": []}))
    check("own name and phone can be changed", a("POST", "/api/me", {"name": "Karim", "phone": "+880 1811 111111"})[1]["phone"] == "+880 1811 111111")
    print("Username")
    named = lambda name, phone=a: phone("POST", "/api/me", {"username": name})
    check("a user chooses one", named("Karim.99")[1].get("username") == "karim.99")
    check("login with it, in capitals too", a.login(" KARIM.99 ", "technician-1")[0] == 200)
    check("the email still works", a.login("karim@example.com", "technician-1")[0] == 200)
    check("nobody else can take it", named("karim.99", b)[0] == 400 and nobody("POST", "/api/register", {
        "name": "Other", "email": "other@example.com", "password": "technician-1", "username": "KARIM.99"})[0] == 400)
    check("not like an email, not too short", named("rahim@example.com")[0] == 400 and named("ab")[0] == 400)
    check("it can be removed", named("")[1].get("username") == "" and a.login("karim.99", "technician-1")[0] == 400)
    check("the first admin can still log in as admin", Phone(base).login("admin", "admin-secret-1")[0] == 200)

    print("Admin rights")
    check("a user cannot open admin pages", a("GET", "/admin")[0] == 303 and a("GET", "/admin/export.zip")[0] == 303)
    check("a user cannot approve or promote", a("POST", f"/admin/users/{ka}/make-admin")[0] == 303)

    print("Cases")
    case = a("POST", "/api/cases", {"equipment_id": "generator-any", "site": "Tower", "unit_id": "G1", "technician": "X"})[1]["case_id"]
    status, got = a("GET", f"/api/cases/{case}")
    check("own case opens, with the account's name on it", status == 200 and got["case"]["technician"] == "Karim", got)
    check("another user cannot open, answer or finish it",
          {b("GET", f"/api/cases/{case}")[0], b("POST", f"/api/cases/{case}/close")[0],
           b("POST", f"/api/cases/{case}/reopen")[0], b("GET", f"/report/{case}")[0]} == {404})
    check("own history only", len(a("GET", "/api/history")[1]) == 1 and b("GET", "/api/history")[1] == [])
    check("the admin sees it", len(admin("GET", "/api/history")[1]) == 1 and admin("GET", f"/api/cases/{case}")[0] == 200)
    p = b("GET", "/api/projects")[1][0]
    check("project names are shared, the count of own cases is not", (p["cases"], p["mine"]) == (1, 0), p)
    check("a generator case without a Product Number", a("POST", "/api/cases", {"equipment_id": "generator-any", "site": "Tower"})[0] == 200)
    a("POST", "/api/units/generator/G1/service", {"date": "2026-01-01", "notes": "oil"})
    check("a service carries the account's name",
          a("GET", "/api/units/generator/G1/maintenance")[1]["services"][0]["technician"] == "Karim")
    check("the report opens", a("GET", f"/report/{case}")[0] == 200)

    print("Language and numbers in a case")
    bangla = lambda x: bool(re.search("[\u0980-\u09ff]", json.dumps(x, ensure_ascii=False)))
    check("messages in English", not bangla(a.login("karim@example.com", "nope")[1]))
    check("equipment texts in English", not bangla(a("GET", "/api/modules")[1]), a("GET", "/api/modules"))
    pages = [a("GET", f"/report/{case}")[1].decode()] + [admin("GET", x)[1].decode() for x in (
        "/admin", "/admin/users", "/admin/users/add", "/admin/cases", "/admin/data", "/admin/units", "/admin/log", "/admin/email")]
    check("report and admin pages in English", not any(map(bangla, pages)), [bangla(x) for x in pages])
    review = ("faults", "trees", "tables", "components", "gaps", "findings", "maintenance")
    check("all review pages open", all(admin("GET", f"/admin/{x}")[0] == 200 for x in review), [admin("GET", f"/admin/{x}")[0] for x in review])
    find = lambda query: case in admin("GET", "/admin/cases?" + query)[1].decode()
    check("cases: search and one user's cases", find("") and find(f"user={ka}") and not find(f"user={ra}") and not find("q=no-such-word"))
    a.english(False)
    check("the same in Bangla", bangla(a.login("karim@example.com", "nope")[1]) and bangla(a("GET", "/api/modules")[1])
          and "মূল অভিযোগ" in a("GET", f"/report/{case}")[1].decode())
    db_file = tmp / "mad_ai.sqlite3"
    ask = {"text": "Voltage?", "answer_type": "number", "unit": "V", "min": "", "max": "", "call_if": "always", "why": "", "cause_ids": []}
    with sqlite3.connect(db_file) as con:
        con.execute("INSERT OR REPLACE INTO translations (lang, source, text) VALUES ('en', 'ভোল্টেজ কত?', 'Voltage?')")
    form = "--x\r\nContent-Disposition: form-data; name=\"text\"\r\n\r\nEngine cranks but does not start\r\n--x--\r\n".encode()
    r = a.open(urllib.request.Request(f"{base}/api/cases/{case}/messages", data=form,
                                      headers={"Content-Type": "multipart/form-data; boundary=x"}))
    first = json.loads(r.read())["messages"][-1]["ask"]
    with sqlite3.connect(db_file) as con:  # the question on the screen: a voltage, asked in Bangla
        asks = [dict(ask, text="ভোল্টেজ কত?"), ask]
        row = con.execute("SELECT id, display_text, meta FROM messages WHERE role = 'assistant' ORDER BY id DESC LIMIT 1").fetchone()
        con.execute("UPDATE messages SET display_text = ?, meta = ? WHERE id = ?", (
            row[1].replace(first["text"], asks[0]["text"]), json.dumps(json.loads(row[2]) | {"ask": asks[0]}), row[0]))
        con.execute("UPDATE case_state SET current = ?, queue = ? WHERE case_id = ?", (json.dumps(asks[0]), json.dumps(asks[1:]), case))
    a("POST", f"/api/cases/{case}/language", {"language": "en"})
    got = a("GET", f"/api/cases/{case}")[1]
    check("switching translates the question on the screen",
          (got["case"]["language"], got["messages"][-1]["ask"]["text"]) == ("en", "Voltage?") and "Voltage?" in got["messages"][-1]["text"], got["messages"][-1])
    check("a word instead of a number is refused", a("POST", f"/api/cases/{case}/answer", {"value": "ভোল্ট"})[0] == 400)
    got = a("POST", f"/api/cases/{case}/answer", {"value": "২৩০ ভোল্ট"})
    check("Bangla digits are accepted", got[0] == 200 and got[1]["messages"][0]["text"] == "230 V", got)

    print("Several questions on one card")
    q = lambda text, kind="yes_no", **more: dict(ask, text=text, answer_type=kind, unit="") | more
    def on_screen(*asks, stage="investigate"):
        with sqlite3.connect(db_file) as con:
            con.execute("UPDATE case_state SET current = ?, queue = ?, answers = '[]', stage = ? WHERE case_id = ?",
                        (json.dumps(asks[0]), json.dumps(asks[1:]), stage, case))
            row = con.execute("SELECT id FROM messages WHERE role = 'assistant' AND hidden = 0 ORDER BY id DESC LIMIT 1").fetchone()
            con.execute("UPDATE messages SET meta = ? WHERE id = ?", (json.dumps({"ask": asks[0], "asks": asks, "say": ""}), row[0]))
    send = lambda *values: a("POST", f"/api/cases/{case}/answer", {"values": list(values)})
    fuel = q("Fuel?", "choice", options=["Diesel", "Gas"], with_previous=True)
    on_screen(q("Alarm?"), fuel, q("Volt?", "number", unit="V", with_previous=True))
    check("one wrong answer: nothing is saved", send("yes", "7", "24")[0] == 400 and send("yes", "0", "x")[0] == 400)
    got = send("yes", "1", "২৪")
    check("all answers together", got[0] == 200 and [x["a"] for x in got[1]["messages"][0]["answers"]] == ["Yes", "Gas", "24 V"], got)
    card = lambda *asks, stage="investigate": len(engine.card({"stage": stage, "current": asks[0], "queue": list(asks[1:])}))
    sys.path.insert(0, str(ROOT))
    from app import engine
    more = [q(f"{i}?", with_previous=True) for i in range(8)]
    check("never more than 5", card(*more) == 5)
    check("the AI's 'ask this alone' is kept", card(q("A?"), q("B?", with_previous=False)) == 1)
    check("repair steps of an older case stay alone", card(q("A?", "done"), more[0]) == 1 and card(*more, stage="repair") == 1)
    check("power off and power on never share a card", card(q("Power off ও lockout করে দেখুন: ঢিলা?"),
          q("Insulated probe দিয়ে voltage কত?", "number", with_previous=True)) == 1)
    check("older saved questions: checks with the power off together",
          card(q("Lock out করে দেখুন: ঢিলা?"), q("Power off অবস্থায় contact পোড়া?"), q("Subcode?")) == 2)
    check("older saved questions: only facts together", card(q("Subcode?", "number"), q("Every landing?"), q("Lock out করে দেখুন: ঢিলা?")) == 2)

    print("The solution and its three buttons")
    def write(case, text):
        form = f"--x\r\nContent-Disposition: form-data; name=\"text\"\r\n\r\n{text}\r\n--x--\r\n".encode()
        r = a.open(urllib.request.Request(f"{base}/api/cases/{case}/messages", data=form,
                                          headers={"Content-Type": "multipart/form-data; boundary=x"}))
        return json.loads(r.read())["messages"][-1]
    def to_solution(case, last):
        """Answer every question until the solution is on the screen."""
        value = {"yes_no": "yes", "number": "24", "choice": "0", "text": "x", "done": "done", "test": "pass"}
        for _ in range(8):
            if last.get("solution"):
                break
            asks = last.get("asks") or [last["ask"]]
            last = a("POST", f"/api/cases/{case}/answer", {"values": [value[x["answer_type"]] for x in asks]})[1]["messages"][-1]
        return last
    press = lambda case, result, values=(): a("POST", f"/api/cases/{case}/result", {"result": result, "values": list(values)})
    def stored(query, *args):
        with sqlite3.connect(db_file) as con:
            return con.execute(query, args).fetchone()[0]
    stage = lambda case: stored("SELECT stage FROM case_state WHERE case_id = ?", case)
    a.english(True)
    for machine in [e["id"] for e in a("GET", "/api/equipment")[1] if e["id"] != "generator-any"][:1] + ["generator-any"]:
        case = a("POST", "/api/cases", {"equipment_id": machine, "site": "Tower", "unit_id": "S-" + machine})[1]["case_id"]
        last = to_solution(case, write(case, "It stops sometimes"))
        steps = last.get("asks") or [{}]
        locks = [i for i, x in enumerate(steps) if x.get("lock")]
        check(f"{machine}: all steps and the test on one card", last.get("solution") and len(steps) > 2
              and steps[-1]["answer_type"] == "verify", last)
        check("exactly one lockout, before the work with the power off", len(locks) == 1, steps)
        check("no answer goes past the three buttons", a("POST", f"/api/cases/{case}/answer", {"value": "done"})[0] == 400)
        check("the same card after opening the case again",
              a("GET", f"/api/cases/{case}")[1]["messages"][-1].get("asks") == steps)
        check("another user cannot press a button", b("POST", f"/api/cases/{case}/result", {"result": "solved"})[0] == 404)
        check("an unknown button is refused", press(case, "maybe")[0] == 400)
        for n in (1, 2, 3):
            got = press(case, "not_solved", ["done"] + [None] * (len(steps) - 2))
            check(f"Not Solved {n}", got[0] == 200 and got[1]["messages"][0]["result"] == "not_solved"
                  and len(got[1]["messages"][0]["answers"]) == 1, got)
            if n < 3:
                last = to_solution(case, got[1]["messages"][-1])
                steps = last["asks"]
        check("after the third: the report for the manufacturer", got[1]["messages"][-1]["stage"] == "escalate"
              and stage(case) == "escalate" and not got[1]["solved"], got)
        check("a button without a solution is refused", press(case, "solved")[0] == 400)

        case = a("POST", "/api/cases", {"equipment_id": machine, "site": "Tower", "unit_id": "S-" + machine})[1]["case_id"]
        steps = to_solution(case, write(case, "It stops sometimes"))["asks"]
        press(case, "not_solved")
        count = lambda: stored("SELECT COUNT(*) FROM evidence WHERE case_id = ?", case)
        steps = to_solution(case, a("GET", f"/api/cases/{case}")[1]["messages"][-1])["asks"]
        before = count()
        got = press(case, "new_error", ["done"])
        check("New Error asks for it, without an AI call", got[0] == 200 and got[1]["messages"][-1]["ask"]["answer_type"] == "text", got)
        check("the values stay, the old fault goes", count() == before + 2 and stage(case) == "confirm"
              and stored("SELECT fault_code FROM case_state WHERE case_id = ?", case) == "")
        last = to_solution(case, a("POST", f"/api/cases/{case}/answer", {"value": "E07"})[1]["messages"][-1])
        check("the three tries start again", engine_attempts(db_file, case) == 0 and last.get("solution"), last)
        got = press(case, "solved", ["done"] * (len(last["asks"]) - 1))
        shown = a("GET", f"/api/cases/{case}")[1]
        check("Problem Solved: saved and closed at once", got[0] == 200 and got[1]["solved"]
              and shown["case"]["status"] != "open", got)
        check("saved as solved, before any rating", stored("SELECT fixed || verified || rating FROM feedback WHERE case_id = ?", case) == "yesyes0")
        got = a("POST", f"/api/cases/{case}/feedback", {"fixed": "yes", "verified": "yes", "rating": 4, "real_cause": "Dirty contact"})
        check("rating and real cause are added", got[0] == 200 and
              stored("SELECT fixed || rating || real_cause FROM feedback WHERE case_id = ?", case) == "yes4Dirty contact", got)
        page = a("GET", f"/report/{case}")
        check("the report has them", page[0] == 200 and b"Dirty contact" in page[1])
        check("a rating outside 0-5 is limited", a("POST", f"/api/cases/{case}/feedback", {"fixed": "yes", "verified": "yes", "rating": 99})[0] == 200
              and stored("SELECT rating FROM feedback WHERE case_id = ?", case) == 5)
    a.english(False)
    from app.engine import _as_solution
    step = lambda text, kind="done": q(text, kind, with_previous=True, how="", call_if="if_no")
    lift = {"module": "lift", "language": "en"}
    own = _as_solution(lift, [step("Switch off main power, lock out and check zero voltage"), step("Clean the contact (power off)"), step("Run it", "verify")])
    check("the AI's own lockout step is not doubled", [bool(x.get("lock")) for x in own] == [True, False, False], own)
    added = _as_solution(lift, [step("Set P04-29 to 1"), step("With the power off and locked out, clean the contact")])
    check("a missing lockout step and test are added", [bool(x.get("lock")) for x in added] == [False, True, False, False]
          and added[-1]["answer_type"] == "verify", added)

    gen = _as_solution({"module": "generator", "language": "bn"}, [step("Controller mode switch OFF-এ রাখুন, ইঞ্জিন বন্ধ থাকুক (চালু হবে না)"),
          step("Fuel filter element বদলান"), step("Lockout খুলে main power চালু করুন")])
    check("work on a part never without a lockout", [bool(x.get("lock")) for x in gen] == [False, True, False, False, False], gen)
    none = _as_solution(lift, [step("P04-29 = 1 সেট করুন"), step("Lockout খুলে main power চালু করুন")])
    check("only a setting: no lockout needed", not any(x.get("lock") for x in none), none)

    print("Elevator: the situation before the chat")
    mods = {m["id"]: m["start_situation"] for m in a("GET", "/api/modules")[1]}
    check("only the elevator asks for it", [k for k, v in mods.items() if v] == ["lift"], mods)
    lift_id = next(e["id"] for e in a("GET", "/api/equipment?module=lift")[1])
    a.english(True)
    new = lambda machine, situation: a("POST", "/api/cases", {"equipment_id": machine, "site": "Situation Tower",
                                                             "language": "en", "situation": situation})
    got = new(lift_id, {"kind": "after_other", "current": "Error code: E41", "earlier": [
        {"error": "E13, subcode 6", "changes": "P04-29 = 1"}, {"error": "  ", "changes": "x"}, {"error": "E50", "changes": ""}]})
    case = got[1]["case_id"]
    check("the earlier errors are kept, empty ones are not", got[0] == 200 and len(got[1]["situation"]) == 3
          and "P04-29 = 1" in got[1]["situation"][1], got)
    shown = a("GET", f"/api/cases/{case}")[1]["case"]
    check("the same after opening the case again", (shown["situation"], shown["current"]) == (got[1]["situation"], "Error code: E41"), shown)
    write(case, "Error code: E41")
    from app import situation as sit
    note = "\n".join(sit.note({"situation": stored("SELECT situation FROM cases WHERE id = ?", case)}))
    check("the AI gets them, with the parameter changes", "E13, subcode 6" in note and "P04-29 = 1" in note and "E50" in note, note)
    check("today's fault is the current error", stored("SELECT fault_code FROM case_state WHERE case_id = ?", case) not in ("E13", "E50"))
    check("the report shows them", b"P04-29 = 1" in a("GET", f"/report/{case}")[1])
    check("New installation, and Go to chat without a situation",
          new(lift_id, {"kind": "new_installation"})[1]["situation"] == ["New installation"] and new(lift_id, {})[1]["situation"] == [])
    check("a wrong situation is ignored", new(lift_id, {"kind": "x", "earlier": 5})[1]["situation"] == []
          and new(lift_id, {"kind": "after_other", "earlier": ["x", None]})[0] == 200)
    check("never for a generator", new("generator-any", {"kind": "new_installation"})[1]["situation"] == [])
    a.english(False)

    print("Passwords and switching off")
    check("forgot: the same answer for known and unknown",
          nobody("POST", "/api/forgot", {"email": "karim@example.com"}) == nobody("POST", "/api/forgot", {"email": "nobody@x.com"}))
    check("the admin sees the request", "Asked for a new password" in admin("GET", "/admin/users")[1].decode())
    page = admin("POST", f"/admin/users/{ka}/reset")[1].decode()
    temp = re.search(r'class="pw">([^<]+)<', page).group(1)
    check("a reset logs the phone out", a("GET", "/api/me")[0] == 401)
    check("temporary password works once and must be changed", a.login("karim@example.com", temp)[1].get("must_change") is True)
    a("POST", "/api/password", {"new": "technician-2"})
    other = Phone(base).english()
    other.login("karim@example.com", "technician-2")
    check("wrong current password refused", a("POST", "/api/password", {"old": "nope", "new": "technician-3"})[0] == 400)
    check("own change works", a("POST", "/api/password", {"old": "technician-2", "new": "technician-3"})[0] == 200)
    check("the other phone is logged out, this one is not", (other("GET", "/api/me")[0], a("GET", "/api/me")[0]) == (401, 200))
    admin("POST", f"/admin/users/{ra}/suspend")
    check("switched off: out at once and no login", (b("GET", "/api/me")[0], b.login("rahim@example.com", "technician-1")[0]) == (401, 403))
    me = ids["boss@example.com"]
    check("an admin cannot switch off or demote themselves",
          {admin("POST", f"/admin/users/{me}/suspend")[0], admin("POST", f"/admin/users/{me}/make-user")[0]} == {400})
    page = admin("POST", "/admin/users/add", form={"name": "New", "email": "new@example.com", "role": "user"})[1].decode()
    c = Phone(base)
    check("an added user logs in with the shown password",
          c.login("new@example.com", re.search(r'class="pw">([^<]+)<', page).group(1))[0] == 200)
    a("POST", "/api/logout")
    check("logout", a("GET", "/api/me")[0] == 401)
    for _ in range(8):
        nobody.login("karim@example.com", "guess-guess")
    check("guessing is stopped, even with the right password then", nobody.login("karim@example.com", "technician-3")[0] == 429)

    print("Export and log")
    status, raw = admin("GET", "/admin/export.zip")
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        z.extract("mad_ai.sqlite3", tmp / "out")
        everything = b"".join(z.read(n) for n in z.namelist())
    out = sqlite3.connect(tmp / "out" / "mad_ai.sqlite3")
    check("the export has the case but no accounts",
          [out.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0] for t in ("cases", "users", "sessions", "audit_log")] == [12, 0, 0, 0])
    check("no password or email address anywhere in the export", b"scrypt$" not in everything and b"karim@example.com" not in everything)
    log = admin("GET", "/admin/log")[1].decode()
    check("the action log has the approval, reset, switch-off and export",
          all(w in log for w in ("approved", "gave a temporary password", "switched off", "/admin/export.zip")))


if __name__ == "__main__":
    main()
