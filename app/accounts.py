"""User accounts: create account, login, passwords, and the admin's user page and action log.

How it works, in short:
- People log in with their email address or an optional username (or with Google / Microsoft / Facebook, app/social.py).
- A new account first proves its email address (a link by email, when MAD AI can send email), then
  waits until an admin approves it: the app is reachable from the internet and every answer costs
  API credit. An admin can also add a person directly, with a temporary password.
- Login gives the phone a random token in a cookie that page scripts cannot read. The database
  keeps only a fingerprint of the token, and only a scrambled form (scrypt) of the password.
- Forgot password: a link by email. When email is not set up (app/mailer.py), a mark on the admin's
  user page instead, and the admin gives a temporary password that must be changed at the next login.
- The first admin account is made at the first start, with a random password (first_admin_file); at
  the first login the admin gives their email address and an own password.
"""

import hashlib
import os
import re
import secrets
import sqlite3
import threading
import time
import urllib.parse
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, Form, HTTPException, Request, Response
from fastapi.responses import HTMLResponse, RedirectResponse
from pydantic import BaseModel

from . import admin_ui, config, db, mailer
from .admin_ui import e as _e
from .i18n import t

router = APIRouter()

COOKIE = "madai_session"
SESSION_DAYS = 30        # a phone stays logged in this long after its last use
MIN_PASSWORD = 8
MAX_WAITING = 200        # accounts waiting for approval; more than this is somebody filling the list
LINK_HOURS = {"verify": 48, "reset": 1}
ROLES = ("user", "admin")  # more roles (accounts, customer care, ...) come when they have a screen


# ---------- Passwords ----------

def hash_password(password):
    salt = secrets.token_bytes(16)
    n, r, p = 2 ** 14, 8, 5
    key = hashlib.scrypt(password.encode(), salt=salt, n=n, r=r, p=p)
    return f"scrypt${n}${r}${p}${salt.hex()}${key.hex()}"


def password_ok(password, stored):
    try:
        _, n, r, p, salt, key = stored.split("$")
        got = hashlib.scrypt(password.encode(), salt=bytes.fromhex(salt), n=int(n), r=int(r), p=int(p))
    except ValueError:
        return False
    return secrets.compare_digest(got.hex(), key)


_NOBODY = hash_password(secrets.token_hex(8))  # checked for unknown names, so they take as long


def temporary_password():
    # No letters or digits that look alike (0/O, 1/l/I): it is read out on the phone or typed over.
    return "".join(secrets.choice("abcdefghjkmnpqrstuvwxyz23456789") for _ in range(10))


def check_new_password(password, login=""):
    if len(password) < MIN_PASSWORD:
        raise HTTPException(400, t(f"পাসওয়ার্ড কমপক্ষে {MIN_PASSWORD} অক্ষরের হতে হবে।",
                                   f"The password needs at least {MIN_PASSWORD} characters."))
    if len(password) > 200:
        raise HTTPException(400, t("পাসওয়ার্ডটি বেশি লম্বা।", "The password is too long."))
    if password.lower() in (login.lower(), login.split("@")[0].lower(),
                            "password", "12345678", "123456789", "1234567890"):
        raise HTTPException(400, t("এই পাসওয়ার্ড অনুমান করা সহজ, অন্যটি দিন।", "This password is too easy to guess."))


# ---------- Email addresses, phone numbers, the app's own address ----------

def email_key(text):
    """One spelling per address: capitals and spaces around it do not matter."""
    return (text or "").strip().lower()[:200]


def valid_email(key):
    return bool(re.fullmatch(r"[^@\s,;<>\"]+@[^@\s,;<>\"]+\.[^@\s,;<>\".]{2,}", key))


def clean_username(text, user_id=0):
    """An optional short name to log in with; "" when left empty. Never like an email address, so a
    name can never stand for somebody else's address."""
    name = (text or "").strip().lower()
    if not name:
        return ""
    if not re.fullmatch(r"[a-z0-9][a-z0-9._-]{2,29}", name):
        raise HTTPException(400, t("ইউজারনেম ৩-৩০ অক্ষর: শুধু ইংরেজি অক্ষর, সংখ্যা এবং . _ -",
                                   "A username has 3 to 30 characters: English letters, digits and . _ -"))
    other = find_user(name)
    if other and other["id"] != user_id:
        raise HTTPException(400, t("এই ইউজারনেম অন্য কেউ নিয়েছেন। অন্যটি দিন।", "This username is taken. Choose another one."))
    return name


def clean_phone(text):
    """An optional phone number as typed, with Bangla digits as ordinary ones; "" when left empty."""
    phone = " ".join((text or "").translate(str.maketrans("০১২৩৪৫৬৭৮৯", "0123456789")).split())
    if phone and not re.fullmatch(r"\+?[\d\s()./-]{6,25}", phone):
        raise HTTPException(400, t("সঠিক ফোন নম্বর লিখুন, অথবা ঘরটি খালি রাখুন।",
                                   "Enter a valid phone number, or leave it empty."))
    return phone


def public_url(request):
    """The https address phones use. Never taken from the request when we know the real one: a
    forged request must not put another address into an email."""
    if config.PUBLIC_URL:
        return config.PUBLIC_URL
    try:
        url = (config.DATA_DIR / "public_url.txt").read_text(encoding="utf-8").strip().rstrip("/")
        if url.startswith("https://"):
            return url
    except OSError:
        pass
    return str(request.base_url).rstrip("/")


# ---------- Database ----------

def _now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def get_user(user_id):
    with db.connect() as c:
        row = c.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
    return dict(row) if row else None


def find_user(login):
    """By email address or username."""
    with db.connect() as c:
        row = c.execute("SELECT * FROM users WHERE login = ? OR username = ? AND username != ''",
                        (email_key(login), email_key(login))).fetchone()
    return dict(row) if row else None


def add_user(name, login, password, role="user", status="new", must_change=False, country="", language="bn",
             phone="", username=""):
    """Add an account ("" as password: none, only Google / Microsoft / Facebook); ValueError when
    the login is already used."""
    try:
        with db.connect() as c:
            cur = c.execute(
                "INSERT INTO users (name, login, password_hash, role, status, must_change, country, language,"
                " created_at, phone, username) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (" ".join(name.split())[:100], email_key(login), hash_password(password) if password else "", role, status,
                 int(must_change), country.strip()[:60], "en" if language == "en" else "bn", _now(), phone, username))
            return cur.lastrowid
    except sqlite3.IntegrityError:
        raise ValueError("login already used") from None


def set_password(user_id, password, must_change=False):
    """New password ("": none). Every phone of this user is logged out."""
    with db.connect() as c:
        c.execute("UPDATE users SET password_hash = ?, must_change = ?, reset_asked_at = '' WHERE id = ?",
                  (hash_password(password) if password else "", int(must_change), user_id))
        c.execute("DELETE FROM sessions WHERE user_id = ?", (user_id,))


def log(actor, action, target="", details=""):
    """The action log: who did what, when. Only ever added to."""
    with db.connect() as c:
        c.execute("INSERT INTO audit_log (at, actor_id, actor, action, target, details) VALUES (?, ?, ?, ?, ?, ?)",
                  (_now(), (actor or {}).get("id"), _who(actor), action, target[:200], details[:500]))


def _who(user):
    return f"{user['name']} ({user['login']})" if user else "-"


def strip_private(path):
    """Take accounts, logins and the action log out of a database copy that leaves this computer.
    VACUUM: without it the deleted rows could still be read from the file."""
    conn = sqlite3.connect(path)
    try:
        for table in ("sessions", "identities", "email_links", "audit_log", "users"):
            conn.execute(f"DELETE FROM {table}")
        conn.commit()
        conn.execute("VACUUM")
    finally:
        conn.close()


# ---------- First admin ----------

def first_admin_file():
    return config.DATA_DIR / "first_admin_password.txt"


def ensure_first_admin():
    """First start: make the account "admin" with a random password. It is written to a file on this
    computer (the start page shows it) that is deleted once the password has been changed."""
    with db.connect() as c:
        if c.execute("SELECT 1 FROM users WHERE role = 'admin'").fetchone():
            return
    give_admin_password()


def first_admin_login():
    """The login of the first account ("admin", later the admin's email address)."""
    with db.connect() as c:
        row = c.execute("SELECT login FROM users ORDER BY id LIMIT 1").fetchone()
    return row["login"] if row else "admin"


def give_admin_password(login="admin"):
    """Make (or repair) an admin account with a new temporary password. Also used by
    scripts/reset_admin.py when the only admin forgot theirs."""
    password = temporary_password()
    user = find_user(login)
    if user:
        login = user["login"]
        set_password(user["id"], password, must_change=True)
        with db.connect() as c:
            c.execute("UPDATE users SET role = 'admin', status = 'active' WHERE id = ?", (user["id"],))
    else:
        add_user("Admin", login, password, "admin", "active", must_change=True, country=config.COUNTRY)
    log(None, "admin password made on the server computer", login)
    path = first_admin_file()
    path.unlink(missing_ok=True)
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)  # only this computer's user reads it
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        f.write(f"{email_key(login)}\n{password}\n")
    return password


# ---------- Slowing down password guessing (kept in memory; a restart clears it) ----------

_tries = {}
_tries_lock = threading.Lock()


def _limited(key, most, minutes, add=False):
    """True when `key` was counted `most` times or more in the last `minutes`."""
    now = time.time()
    with _tries_lock:
        if len(_tries) > 5000:
            for k in [k for k, v in _tries.items() if not v or v[-1] < now - 3600]:
                del _tries[k]
        times = [x for x in _tries.get(key, []) if x > now - minutes * 60]
        full = len(times) >= most
        if add:
            times.append(now)
        _tries[key] = times[-most:]
    return full


def _ip(request):
    return request.client.host if request.client else "?"


# ---------- Who is asking? ----------

def _fingerprint(token):
    return hashlib.sha256(token.encode()).hexdigest()


def session_user(request: Request):
    """The logged-in person, also when they still have to change a temporary password."""
    token = request.cookies.get(COOKIE, "")
    if token:
        limit = (datetime.now(timezone.utc) - timedelta(days=SESSION_DAYS)).isoformat(timespec="seconds")
        with db.connect() as c:
            row = c.execute("SELECT users.*, sessions.last_used FROM sessions JOIN users ON users.id = sessions.user_id"
                            " WHERE token_hash = ? AND last_used > ? AND users.status = 'active'",
                            (_fingerprint(token), limit)).fetchone()
            # Once an hour is enough to know the phone is still used.
            if row and row["last_used"][:13] != _now()[:13]:
                c.execute("UPDATE sessions SET last_used = ? WHERE token_hash = ?", (_now(), _fingerprint(token)))
        if row:
            return dict(row)
    raise HTTPException(401, t("লগইন করুন।", "Please log in."))


def current_user(user=Depends(session_user)):
    if user["must_change"]:
        raise HTTPException(403, "password_change_required")
    return user


def own_case(case_id: str, user=Depends(current_user)):
    """Technicians open only their own cases; an admin opens all. Somebody else's case looks like
    a case that does not exist."""
    case = db.get_case(case_id)
    if not case or (user["role"] != "admin" and case["user_id"] != user["id"]):
        raise HTTPException(404, t("কেসটি পাওয়া যায়নি।", "Case not found."))
    return user


def check_admin(request: Request):
    """For the admin pages. Not an admin: to the start page, where one can log in. Every change is
    written to the action log (the user page writes its own, clearer lines)."""
    try:
        user = current_user(session_user(request))
    except HTTPException:
        user = None
    if not user or user["role"] != "admin":
        raise HTTPException(303, "admin only", headers={"Location": "/"})
    path = request.url.path
    if (request.method == "POST" and not path.startswith("/admin/users")) or path == "/admin/export.zip":
        log(user, "admin page", path, request.url.query)
    return user


# ---------- Links by email ----------

def _new_link(kind, user_id):
    token = secrets.token_urlsafe(32)
    with db.connect() as c:
        # Earlier links stay good until one is used: people open whichever mail they see first.
        c.execute("INSERT INTO email_links (token_hash, kind, user_id, created_at) VALUES (?, ?, ?, ?)",
                  (_fingerprint(token), kind, user_id, _now()))
    return token


def _link_user(kind, token):
    limit = (datetime.now(timezone.utc) - timedelta(hours=LINK_HOURS[kind])).isoformat(timespec="seconds")
    with db.connect() as c:
        row = c.execute("SELECT users.* FROM email_links JOIN users ON users.id = email_links.user_id"
                        " WHERE token_hash = ? AND kind = ? AND email_links.created_at > ?",
                        (_fingerprint(token), kind, limit)).fetchone()
    if not row:
        raise HTTPException(400, t("লিংকটির মেয়াদ শেষ বা আগেই ব্যবহার হয়েছে। নতুন লিংক চান।",
                                   "This link has expired or was already used. Ask for a new one."))
    return dict(row)


def _link_used(kind, user_id):
    with db.connect() as c:
        c.execute("DELETE FROM email_links WHERE kind = ? AND user_id = ?", (kind, user_id))


# The token stands behind the "#": browsers do not send that part to servers or into logs, and mail
# programs that open links to check them do not use it up.
def send_verify_link(user, request, wait=False):
    """At most 3 an hour for one address, so nobody can fill a stranger's mailbox."""
    if not mailer.configured() or _limited(f"mail {user['login']}", 3, 60, add=True):
        return
    link, lang = f"{public_url(request)}/#verify={_new_link('verify', user['id'])}&lang={user['language']}", user["language"]
    mail = (user["login"], t("MAD AI: আপনার ইমেইল নিশ্চিত করুন", "MAD AI: confirm your email address", lang),
            t(f"{user['name']},\n\nআপনার MAD AI অ্যাকাউন্টের ইমেইল নিশ্চিত করতে এই লিংকে চাপুন (৪৮ ঘণ্টা কাজ করবে):\n\n"
              f"{link}\n\nআপনি অ্যাকাউন্ট না খুলে থাকলে এই ইমেইল উপেক্ষা করুন।\n\nMAD AI",
              f"{user['name']},\n\nOpen this link to confirm the email address of your MAD AI account (it works for "
              f"48 hours):\n\n{link}\n\nIf you did not create an account, ignore this email.\n\nMAD AI", lang))
    (mailer.send if wait else mailer.send_later)(*mail, button=t("ইমেইল নিশ্চিত করুন", "Confirm my email", lang))


def _send_reset_link(user, request):
    link, lang = f"{public_url(request)}/#reset={_new_link('reset', user['id'])}&lang={user['language']}", user["language"]
    mailer.send_later(
        user["login"], t("MAD AI: নতুন পাসওয়ার্ড", "MAD AI: new password", lang),
        t(f"{user['name']},\n\nনতুন পাসওয়ার্ড দিতে এই লিংকে চাপুন (১ ঘণ্টা কাজ করবে):\n\n{link}\n\n"
          "আপনি না চেয়ে থাকলে এই ইমেইল উপেক্ষা করুন; আপনার পাসওয়ার্ড বদলাবে না।\n\nMAD AI",
          f"{user['name']},\n\nOpen this link to choose a new password (it works for 1 hour):\n\n{link}\n\n"
          "If you did not ask for this, ignore this email: your password stays the same.\n\nMAD AI", lang),
        button=t("নতুন পাসওয়ার্ড দিন", "Choose a new password", lang), on_error=lambda: _ask_admin_for_reset(user))  # the admin can still help


def _ask_admin_for_reset(user):
    if not get_user(user["id"])["reset_asked_at"]:
        with db.connect() as c:
            c.execute("UPDATE users SET reset_asked_at = ? WHERE id = ?", (_now(), user["id"]))


def unproved(user):
    """Nobody can approve this account yet: its owner has not opened the link in our email. Without
    email set up there is no link, so then the admin decides alone. A rejected account that never
    confirmed stays blocked too (accounts the admin made start with must_change)."""
    return mailer.configured() and not user["email_verified"] and (
        user["status"] in ("new", "unverified")
        or (user["status"] == "suspended" and not user["last_login"] and not user["must_change"]))


def tell_admins(user, request):
    """An email to the admins: somebody confirmed their email address and waits for approval."""
    if not mailer.configured() or _limited("tell admins", 20, 60, add=True):
        return
    with db.connect() as c:
        admins = [dict(r) for r in c.execute("SELECT * FROM users WHERE role = 'admin' AND status = 'active'")]
    for a in admins:
        if valid_email(a["login"]):
            mailer.send_later(
                a["login"], t("MAD AI: নতুন অ্যাকাউন্ট অপেক্ষায়", "MAD AI: a new account is waiting", a["language"]),
                t("অনুমোদনের অপেক্ষায়:", "Waiting for your approval:", a["language"])
                + f"\n\n{user['name']}\n{user['login']}"
                + (t(" (ইমেইল নিশ্চিত করেছেন ✓)", " (email confirmed ✓)", a["language"]) if get_user(user["id"])["email_verified"] else "")
                + f"\n\n{public_url(request)}/admin/users\n\nMAD AI",
                button=t("ইউজারের পাতা খুলুন", "Open the users page", a["language"]))


def forget_strangers(user):
    """The owner of an email address has just proved it is theirs. If nobody had checked it before,
    everything that could open the account until now (password, phones, Microsoft or Facebook) may
    belong to somebody who only typed the address: remove it."""
    if not user["email_verified"]:
        set_password(user["id"], "")
        with db.connect() as c:
            c.execute("DELETE FROM identities WHERE user_id = ?", (user["id"],))


# ---------- Routes for the app ----------

def _public(user):
    return {k: user[k] for k in ("id", "name", "login", "role", "country", "language", "created_at", "phone", "username")} | {
        "must_change": bool(user["must_change"]), "has_password": bool(user["password_hash"]),
        "needs_email": not valid_email(user["login"]), "email_verified": bool(user["email_verified"])}


def start_session(request, response, user):
    token = secrets.token_urlsafe(32)
    with db.connect() as c:
        c.execute("INSERT INTO sessions (token_hash, user_id, created_at, last_used, device) VALUES (?, ?, ?, ?, ?)",
                  (_fingerprint(token), user["id"], _now(), _now(), request.headers.get("user-agent", "")[:200]))
        c.execute("UPDATE users SET last_login = ? WHERE id = ?", (_now(), user["id"]))
    _set_cookie(request, response, token)


def _set_cookie(request, response, token):
    # httponly: page scripts cannot read it. samesite: other websites cannot use it. secure: never
    # sent over plain http once the phone came in through the https link.
    response.set_cookie(COOKIE, token, max_age=SESSION_DAYS * 86400, httponly=True, samesite="lax",
                        secure=request.url.scheme == "https", path="/")


def _too_many():
    return HTTPException(429, t("অনেকবার ভুল হয়েছে। ১৫ মিনিট পরে চেষ্টা করুন।", "Too many tries. Wait 15 minutes."))


class LoginIn(BaseModel):
    login: str
    password: str


@router.post("/api/login")
def login(body: LoginIn, request: Request, response: Response):
    user = find_user(body.login)
    key = user["login"] if user else email_key(body.login)  # email and username count together
    near, all_ = f"login {key} {_ip(request)}", f"login {key}"
    if _limited(near, 8, 15) or _limited(all_, 50, 15):
        raise _too_many()
    if not password_ok(body.password[:200], (user or {}).get("password_hash") or _NOBODY) or not user:
        _limited(near, 8, 15, add=True)
        _limited(all_, 50, 15, add=True)
        raise HTTPException(400, t("ইমেইল / ইউজারনেম বা পাসওয়ার্ড ভুল।", "Wrong email / username or password."))
    if user["status"] == "unverified":
        send_verify_link(user, request)
        raise HTTPException(403, t("আগে আপনার ইমেইল নিশ্চিত করুন: ইনবক্সে (বা Spam-এ) MAD AI-এর লিংকে চাপুন।",
                                   "Confirm your email first: open the MAD AI link in your inbox (or spam folder)."))
    if user["status"] == "new":
        raise HTTPException(403, t("অ্যাকাউন্টটি এখনো অনুমোদন হয়নি। অ্যাডমিন অনুমোদন করলে লগইন করতে পারবেন।",
                                   "Your account is waiting for the admin's approval."))
    if user["status"] != "active":
        raise HTTPException(403, t("এই অ্যাকাউন্ট বন্ধ আছে। অ্যাডমিনের সাথে কথা বলুন।",
                                   "This account is switched off. Talk to your admin."))
    start_session(request, response, user)
    return _public(user)


@router.post("/api/logout")
def logout(request: Request, response: Response):
    with db.connect() as c:
        c.execute("DELETE FROM sessions WHERE token_hash = ?", (_fingerprint(request.cookies.get(COOKIE, "")),))
    response.delete_cookie(COOKIE, path="/")
    return {"ok": True}


def too_many_new(request):
    """Is somebody filling the list with accounts? 30 an hour from one address: colleagues in one
    office share an address."""
    with db.connect() as c:
        waiting = c.execute("SELECT COUNT(*) FROM users WHERE status IN ('new', 'unverified')").fetchone()[0]
    return waiting >= MAX_WAITING or _limited(f"register {_ip(request)}", 30, 60, add=True)


class RegisterIn(BaseModel):
    name: str
    email: str
    password: str
    country: str = ""
    phone: str = ""
    username: str = ""
    language: str = "bn"


@router.post("/api/register")
def register(body: RegisterIn, request: Request):
    """Returns what comes next: "verify" (the link by email) or "approval"."""
    name = " ".join(body.name.split())[:100]
    if len(name) < 2:
        raise HTTPException(400, t("আপনার নাম লিখুন।", "Enter your name."))
    key = email_key(body.email)
    if not valid_email(key):
        raise HTTPException(400, t("সঠিক ইমেইল লিখুন।", "Enter a valid email address."))
    phone = clean_phone(body.phone)
    check_new_password(body.password, key)
    old = find_user(key)
    username = clean_username(body.username, old["id"] if old and old["status"] == "unverified" else 0)
    if username and body.password.lower() == username:
        check_new_password(body.password, username)
    if too_many_new(request):
        raise HTTPException(429, t("এখন নতুন অ্যাকাউন্ট খোলা যাচ্ছে না। পরে চেষ্টা করুন।",
                                   "New accounts cannot be created right now. Try again later."))
    by_mail = mailer.configured()
    if old and old["status"] == "unverified":
        # Nobody has proved this address yet: the newest try counts, so a stranger who typed it
        # first cannot keep its owner out.
        forget_strangers(old)
        _link_used("verify", old["id"])  # an earlier link would confirm this new password
        set_password(old["id"], body.password)
        with db.connect() as c:
            c.execute("UPDATE users SET name = ?, phone = ?, username = ?, country = ?, language = ? WHERE id = ?",
                      (name, phone, username, body.country.strip()[:60], "en" if body.language == "en" else "bn", old["id"]))
        user = get_user(old["id"])
    else:
        try:
            user = get_user(add_user(name, key, body.password, country=body.country or config.COUNTRY,
                                     language=body.language, phone=phone, username=username, status="unverified" if by_mail else "new"))
        except ValueError:
            raise HTTPException(400, t("এই ইমেইল দিয়ে আগেই অ্যাকাউন্ট আছে।",
                                       "There is already an account with this email.")) from None
        log(None, "account created", key, name)
    if not by_mail:
        return {"next": "approval"}
    try:
        send_verify_link(user, request, wait=True)
    except (OSError, mailer.smtplib.SMTPException) as e:
        print(f"email was not sent: {type(e).__name__}: {e}")
        raise HTTPException(502, t("ইমেইল পাঠানো যায়নি। ঠিকানাটি দেখে একটু পরে আবার চেষ্টা করুন।",
                                   "The email could not be sent. Check the address and try again shortly.")) from None
    return {"next": "verify"}


class LinkIn(BaseModel):
    token: str
    new: str = ""


@router.post("/api/verify")
def verify(body: LinkIn, request: Request):
    """The link from the "confirm your email" mail."""
    user = _link_user("verify", body.token)
    _link_used("verify", user["id"])
    with db.connect() as c:
        c.execute("UPDATE users SET email_verified = 1,"
                  " status = CASE status WHEN 'unverified' THEN 'new' ELSE status END WHERE id = ?", (user["id"],))
    log(user, "email confirmed", user["login"])
    if user["status"] == "unverified":
        tell_admins(user, request)
    return {"status": get_user(user["id"])["status"]}


class ForgotIn(BaseModel):
    email: str


@router.post("/api/forgot")
def forgot(body: ForgotIn, request: Request):
    """Sends a link by email, or marks the account on the admin's user page. The answer is always
    the same, so nobody can find out this way who has an account."""
    if not _limited(f"forgot {_ip(request)}", 20, 60, add=True):
        user = find_user(body.email)
        if user and not _limited(f"mail {user['login']}", 3, 60, add=True):
            if mailer.configured() and valid_email(user["login"]):
                _send_reset_link(user, request)
            else:
                _ask_admin_for_reset(user)
            log(user, "forgot password", user["login"])
    return {"ok": True}


@router.post("/api/reset")
def reset(body: LinkIn, request: Request):
    """The link from the "new password" mail. It also proves the email address."""
    user = _link_user("reset", body.token)
    check_new_password(body.new, user["login"])
    _link_used("reset", user["id"])
    forget_strangers(user)
    set_password(user["id"], body.new)
    with db.connect() as c:
        c.execute("UPDATE users SET email_verified = 1,"
                  " status = CASE status WHEN 'unverified' THEN 'new' ELSE status END WHERE id = ?", (user["id"],))
    _first_admin_done(user["login"])
    log(user, "password changed with the email link", user["login"])
    if user["status"] == "unverified":
        tell_admins(user, request)
    return {"status": get_user(user["id"])["status"]}


@router.get("/api/me")
def me(request: Request, response: Response, user=Depends(session_user)):
    _set_cookie(request, response, request.cookies[COOKIE])  # 30 days again from today
    if user["role"] != "admin" or user["must_change"]:
        return _public(user)
    return _public(user) | {"waiting": admin_ui.waiting()}  # the red number on the menu


class MeIn(BaseModel):
    language: str | None = None
    name: str | None = None
    phone: str | None = None
    username: str | None = None


@router.post("/api/me")
def me_save(body: MeIn, user=Depends(current_user)):
    new = {}
    if body.language is not None:
        new["language"] = "en" if body.language == "en" else "bn"
    if body.name is not None:
        new["name"] = " ".join(body.name.split())[:100]
        if len(new["name"]) < 2:
            raise HTTPException(400, t("আপনার নাম লিখুন।", "Enter your name."))
    if body.phone is not None:
        new["phone"] = clean_phone(body.phone)
    if body.username is not None:
        new["username"] = clean_username(body.username, user["id"])
    if new:
        with db.connect() as c:
            c.execute(f"UPDATE users SET {', '.join(k + ' = ?' for k in new)} WHERE id = ?", (*new.values(), user["id"]))
    return _public(get_user(user["id"]))


class PasswordIn(BaseModel):
    old: str = ""
    new: str
    email: str = ""  # only the first admin, who starts without one


@router.post("/api/password")
def change_password(body: PasswordIn, request: Request, response: Response, user=Depends(session_user)):
    """Change one's own password. Other phones are logged out; this one stays logged in."""
    key = f"password {user['id']}"
    if _limited(key, 8, 15):
        raise _too_many()
    # A temporary password was typed a moment ago to get here: not asked again. Somebody who only
    # uses Google / Microsoft / Facebook has none yet.
    if not user["must_change"] and user["password_hash"] and not password_ok(body.old[:200], user["password_hash"]):
        _limited(key, 8, 15, add=True)
        raise HTTPException(400, t("বর্তমান পাসওয়ার্ড ভুল।", "The current password is wrong."))
    email = user["login"]
    if not valid_email(email):
        email = email_key(body.email)
        if not valid_email(email):
            raise HTTPException(400, t("সঠিক ইমেইল লিখুন।", "Enter a valid email address."))
        if find_user(email):
            raise HTTPException(400, t("এই ইমেইল দিয়ে আগেই অ্যাকাউন্ট আছে।", "There is already an account with this email."))
    check_new_password(body.new, email)
    if password_ok(body.new, user["password_hash"]):
        raise HTTPException(400, t("আগেরটির চেয়ে আলাদা পাসওয়ার্ড দিন।", "Choose a different password."))
    set_password(user["id"], body.new)
    if email != user["login"]:
        with db.connect() as c:
            # The first admin keeps the name they started with: "admin" or the email, both work.
            c.execute("UPDATE users SET login = ?, username = ? WHERE id = ?",
                      (email, user["username"] or user["login"], user["id"]))
    start_session(request, response, user)
    _first_admin_done(user["login"])
    now = get_user(user["id"])
    log(now, "password changed", email)
    if email != user["login"]:
        send_verify_link(now, request)
    return _public(now)


def _first_admin_done(login):
    """The password in the first-admin file is no longer the right one: delete the file."""
    path = first_admin_file()
    if path.exists() and path.read_text(encoding="utf-8").split("\n")[0] == login:
        path.unlink()


# ---------- Admin: users and the action log ----------

def _status_chip(status):
    name, kind = {"unverified": (t("ইমেইল নিশ্চিত করেননি", "Email not confirmed"), ""), "new": (t("অপেক্ষায়", "Waiting"), "warn"),
                  "active": (t("চালু", "Active"), "good"), "suspended": (t("বন্ধ", "Switched off"), "bad")}.get(status, (status, ""))
    return admin_ui.chip(name, kind)


_time = lambda at: _e((at or "")[:16].replace("T", " ")) or "-"


def _user_buttons(u, me):
    act = lambda action, label, kind="", ask="": admin_ui.button(f"/admin/users/{u['id']}/{action}", label, kind, ask)
    name = u["name"]
    if unproved(u):
        return ('<p class="meta">' + t("ইনবক্সের লিংকে চেপে ইমেইল নিশ্চিত করলে তবেই অনুমোদন দেওয়া যাবে। তখন আপনি ইমেইল পাবেন।",
                                       "Can be approved only after this person opens the link in their inbox. You then get an email.")
                + '</p><div class="buttons">' + act("resend", t("লিংক আবার পাঠান", "Send the link again"))
                + ("" if u["status"] == "suspended" else act("suspend", t("না", "Reject"), "danger",
                   t(f"{name}: অনুমোদন দেবেন না?", f"Reject {name}?"))) + "</div>")
    if u["status"] in ("new", "unverified"):
        return '<div class="buttons">' + act("activate", t("✓ অনুমোদন", "✓ Approve"), "go") + act(
            "suspend", t("না", "Reject"), "danger", t(f"{name}: অনুমোদন দেবেন না?", f"Reject {name}?")) + "</div>"
    if u["id"] == me["id"]:
        return '<p class="meta">' + t("এটি আপনি। নিজের পাসওয়ার্ড অ্যাপের ⋮ মেনু থেকে বদলান।",
                                      "This is you. Change your own password in the app's ⋮ menu.") + "</p>"
    reset = act("reset", t("🔑 অস্থায়ী পাসওয়ার্ড দিন", "🔑 Give a temporary password"), "go" if u["reset_asked_at"] else "",
                t(f"{name}-কে অস্থায়ী পাসওয়ার্ড দেবেন? তাঁর সব ফোন লগআউট হবে।",
                  f"Give {name} a temporary password? Their phones are logged out."))
    role = (act("make-user", t("অ্যাডমিন থেকে সরান", "Remove as admin"), "danger",
                t(f"{name} আর অ্যাডমিন থাকবেন না?", f"{name} will no longer be an admin?")) if u["role"] == "admin" else
            act("make-admin", t("অ্যাডমিন করুন", "Make admin"), "",
                t(f"{name}-কে অ্যাডমিন করবেন? অ্যাডমিন সব কেস দেখেন ও সব ইউজার পরিচালনা করেন।",
                  f"Make {name} an admin? Admins see every case and manage all users.")))
    if u["status"] != "active":
        return '<div class="buttons">' + act("activate", t("চালু করুন", "Switch on"), "go") + "</div>"
    off = act("suspend", t("অ্যাকাউন্ট বন্ধ করুন", "Switch off the account"), "danger",
              t(f"{name}-এর অ্যাকাউন্ট বন্ধ করবেন?", f"Switch off the account of {name}?"))
    first = f'<div class="buttons">{reset}</div>' if u["reset_asked_at"] else ""
    return first, "" if first else reset, role, off


@router.get("/admin/users", response_class=HTMLResponse)
def admin_users(q: str = "", show: str = "", done: str = "", me=Depends(check_admin)):
    with db.connect() as c:
        users = [dict(r) for r in c.execute(
            "SELECT users.*, (SELECT COUNT(*) FROM cases WHERE cases.user_id = users.id) AS cases,"
            " (SELECT GROUP_CONCAT(provider, ', ') FROM identities WHERE identities.user_id = users.id) AS social"
            " FROM users ORDER BY status = 'new' DESC, reset_asked_at != '' DESC, name COLLATE NOCASE").fetchall()]
    groups = {"": users, "waiting": [u for u in users if u["status"] == "new" or (u["status"] == "active" and u["reset_asked_at"])],
              "admins": [u for u in users if u["role"] == "admin"], "off": [u for u in users if u["status"] == "suspended"]}
    names = {"": t("সবাই", "All"), "waiting": t("অপেক্ষায়", "Waiting"), "admins": t("অ্যাডমিন", "Admins"), "off": t("বন্ধ", "Switched off")}
    rows, words = groups.get(show, users), q.strip().lower()
    if words:
        rows = [u for u in users if any(words in u[k].lower() for k in ("name", "login", "username", "phone"))]

    cards = ""
    for u in rows:
        buttons = _user_buttons(u, me)
        more = ""
        if isinstance(buttons, tuple):  # an active colleague: the seldom used actions behind "⋯"
            buttons, *hidden = buttons
            more = f'<details class="more"><summary aria-label="{t("আরও", "More")}">⋯</summary><div>{"".join(hidden)}</div></details>'
        checked = "✓" if u["email_verified"] else t("(ইমেইল যাচাই হয়নি)", "(email not checked)")
        facts = " · ".join(_e(x) for x in (u["username"] and "@" + u["username"], u["phone"], u["country"], u["social"]) if x)
        cards += (f'<div class="card {"new" if u["status"] == "new" or u["reset_asked_at"] else "off" if u["status"] == "suspended" else ""}">'
                  f'<div class="person"><span class="face" aria-hidden="true">{_e(u["name"][:1].upper())}</span><div>'
                  f'<h3>{_e(u["name"])} {_status_chip(u["status"])}{admin_ui.chip(t("অ্যাডমিন", "Admin"), "info") if u["role"] == "admin" else ""}</h3>'
                  f'<p class="meta">{_e(u["login"])} {checked}</p>' + (f'<p class="meta">{facts}</p>' if facts else "")
                  + f'<p class="meta"><a href="/admin/cases?user={u["id"]}">{t("কেস", "Cases")}: {u["cases"]}</a> · '
                  f'{t("শেষ লগইন", "Last login")} {_time(u["last_login"])}</p></div>{more}</div>'
                  + (admin_ui.note("🔑 " + t("পাসওয়ার্ড ভুলে গেছেন। আগে ফোন করে নিশ্চিত হোন যে তিনিই চেয়েছেন।",
                                             "Asked for a new password. Call them first to be sure it was them."), "warn")
                     if u["reset_asked_at"] else "")
                  + buttons + "</div>")
    body = "" if mailer.configured() else admin_ui.note(
        t("ইমেইল চালু নেই, তাই নতুন ইউজার নিশ্চিত করার লিংক পান না।", "Email is not set up, so new users get no confirmation link.")
        + f' <a href="/admin/email"><b>{t("চালু করুন", "Set it up")}</b></a>', "warn")
    body += f"""<form class="search" method="get"><input name="q" type="search" value="{_e(q)}" placeholder="{t('নাম, ইমেইল বা ইউজারনেম', 'Name, email or username')}" aria-label="{t('খুঁজুন', 'Search')}">
<button aria-label="{t('খুঁজুন', 'Search')}">{admin_ui.icon('search')}</button></form>"""
    body += "" if words else admin_ui.filters([("/admin/users" + (f"?show={k}" if k else ""), names[k], len(v), k == show)
                                               for k, v in groups.items()])
    add = f'<a class="btn go" href="/admin/users/add">{admin_ui.icon("plus")}{t("নতুন ইউজার", "Add user")}</a>'
    told = {"activate": t("অ্যাকাউন্ট চালু হয়েছে।", "The account is active."), "suspend": t("অ্যাকাউন্ট বন্ধ হয়েছে।", "The account is switched off."),
            "resend": t("লিংক পাঠানো হয়েছে (ঘণ্টায় সর্বোচ্চ ৩ বার)।", "The link was sent (at most 3 times an hour)."),
            "make-admin": t("এখন অ্যাডমিন।", "Is an admin now."), "make-user": t("আর অ্যাডমিন নন।", "Is no admin any more.")}.get(done, "")
    return admin_ui.page(t("ইউজার", "Users"), body + (cards or admin_ui.empty(t("কেউ নেই।", "No users found."))), "users",
                         action=add, done=told)


@router.get("/admin/users/add", response_class=HTMLResponse, dependencies=[Depends(check_admin)])
def admin_user_form():
    return _user_form()


def _user_form(error="", name="", email="", username="", role="user"):
    chosen = lambda r: " selected" if r == role else ""
    return admin_ui.page(t("নতুন ইউজার", "Add a user"), (admin_ui.note(_e(error), "bad") if error else "") + f"""<form class="card" method="post" action="/admin/users/add">
<div class="two"><label>{t('নাম', 'Name')}<input name="name" required maxlength="100" value="{_e(name)}"></label>
<label>{t('ইমেইল', 'Email')}<input name="email" type="email" required maxlength="200" autocapitalize="none" value="{_e(email)}"></label>
<label>{t('ইউজারনেম', 'Username')} <small>{t('(ঐচ্ছিক)', '(optional)')}</small><input name="username" maxlength="30" autocapitalize="none" autocomplete="off" spellcheck="false" value="{_e(username)}"></label>
<label>{t('ধরন', 'Role')}<select name="role"><option value="user"{chosen('user')}>{t('ইউজার (টেকনিশিয়ান)', 'User (technician)')}</option><option value="admin"{chosen('admin')}>{t('অ্যাডমিন', 'Admin')}</option></select></label></div>
<button class="go">{t('যোগ করুন', 'Add')}</button></form>""", "users", back="/admin/users",
                         intro=t("একটি অস্থায়ী পাসওয়ার্ড পাবেন; সেটি তাঁকে পাঠান।", "You get a temporary password to send to the person."))


def _password_page(name, login, password, username=""):
    who = login + (f" / {username}" if username else "")
    text = "\n".join([t("MAD AI লগইন", "MAD AI login"), who, t("অস্থায়ী পাসওয়ার্ড: ", "Temporary password: ") + password])
    return admin_ui.page(t("অস্থায়ী পাসওয়ার্ড", "Temporary password"), admin_ui.note(
        t(f"এটি একবারই দেখানো হচ্ছে। এই তথ্য {_e(name)}-কে পাঠান।", f"Shown only once: send this to {_e(name)}."), "warn") + f"""<div class="card">
<p class="meta">{t('লগইন', 'Login')}</p><p><b>{_e(who)}</b></p><p class="meta">{t('অস্থায়ী পাসওয়ার্ড', 'Temporary password')}</p><div class="pw">{_e(password)}</div>
<div class="buttons"><button type="button" data-copy="{_e(text)}" data-copied="{t('কপি হয়েছে', 'Copied')}">{admin_ui.icon('copy')}{t('কপি করুন', 'Copy')}</button>
<button type="button" class="go" data-share="{_e(text)}">{t('পাঠান', 'Send')}</button></div>
<p class="meta">{t('পরের লগইনে তাঁকে নিজের পাসওয়ার্ড দিতে হবে।', 'They choose their own password at the next login.')}</p></div>
<a class="btn" href="/admin/users">{t('ঠিক আছে', 'Done')}</a>""", "users", back="/admin/users")


@router.post("/admin/users/add", response_class=HTMLResponse)
def admin_user_add(name: str = Form(...), email: str = Form(...), role: str = Form("user"), username: str = Form(""),
                   me=Depends(check_admin)):
    key, typed = email_key(email), (name, email, username, role)
    if not name.strip() or not valid_email(key) or role not in ROLES:
        return _user_form(t("নাম এবং সঠিক ইমেইল দিন।", "Enter a name and a valid email address."), *typed)
    try:
        username = clean_username(username)
    except HTTPException as problem:
        return _user_form(problem.detail, *typed)
    password = temporary_password()
    try:
        add_user(name, key, password, role, "active", must_change=True, country=config.COUNTRY, language=me["language"],
                 username=username)
    except ValueError:
        return _user_form(key + ": " + t("আগেই অ্যাকাউন্ট আছে।", "there is already an account."), *typed)
    log(me, f"added {role}", key, name.strip()[:100])
    return _password_page(name.strip(), key, password, username)


@router.post("/admin/users/{user_id}/{action}", response_class=HTMLResponse)
def admin_user_action(user_id: int, action: str, request: Request, me=Depends(check_admin)):
    user = get_user(user_id)
    if not user:
        raise HTTPException(404, "not found")
    if user_id == me["id"]:  # so there is always at least one admin who can get in
        raise HTTPException(400, "You cannot change your own account here.")
    if action == "resend" and unproved(user):
        if user["status"] == "suspended":
            with db.connect() as c:
                c.execute("UPDATE users SET status = 'unverified' WHERE id = ?", (user_id,))
        send_verify_link(user, request)
        log(me, "sent the email link again", _who(user))
        return RedirectResponse("/admin/users?done=resend", status_code=303)
    if action in ("activate", "reset") and unproved(user):
        raise HTTPException(400, t("এই ইমেইল এখনো নিশ্চিত হয়নি, তাই অনুমোদন দেওয়া যাবে না।",
                                   "This email address is not confirmed yet, so the account cannot be approved."))
    if action == "reset":
        password = temporary_password()
        set_password(user_id, password, must_change=True)
        log(me, "gave a temporary password", _who(user))
        return _password_page(user["name"], user["login"], password, user["username"])
    change = {"activate": ("status", "active"), "suspend": ("status", "suspended"),
              "make-admin": ("role", "admin"), "make-user": ("role", "user")}.get(action)
    if not change:
        raise HTTPException(404, "not found")
    with db.connect() as c:
        c.execute(f"UPDATE users SET {change[0]} = ? WHERE id = ?", (change[1], user_id))
        if action == "suspend":
            c.execute("DELETE FROM sessions WHERE user_id = ?", (user_id,))
    log(me, {"activate": "approved / switched on", "suspend": "switched off",
             "make-admin": "made admin", "make-user": "made user"}[action], _who(user), f"was {user[change[0]]}")
    if action == "activate" and user["status"] == "new" and mailer.configured():
        mailer.send_later(user["login"], t("MAD AI: আপনার অ্যাকাউন্ট চালু হয়েছে", "MAD AI: your account is ready", user["language"]),
                          t("আপনার অ্যাকাউন্ট অনুমোদন হয়েছে। এখন লগইন করতে পারেন:",
                            "Your account was approved. You can log in now:", user["language"])
                          + f"\n\n{public_url(request)}/\n\nMAD AI", button=t("MAD AI খুলুন", "Open MAD AI", user["language"]))
    return RedirectResponse(f"/admin/users?done={action}", status_code=303)


@router.get("/admin/log", response_class=HTMLResponse, dependencies=[Depends(check_admin)])
def admin_log():
    with db.connect() as c:
        rows = c.execute("SELECT * FROM audit_log ORDER BY id DESC LIMIT 500").fetchall()
    return admin_ui.page(t("কাজের তালিকা", "Action log"), admin_ui.table(
        [t("সময়", "Time") + " (UTC)", t("কে", "Who"), t("কী", "What"), t("কার জন্য", "For"), t("বিস্তারিত", "Details")],
        [[_time(r["at"])] + [_e(r[k]) for k in ("actor", "action", "target", "details")] for r in rows]), "log",
        intro=t("সবশেষ ৫০০টি কাজ। এখানে কিছু বদলানো বা মোছা যায় না।", "The newest 500 actions. Nothing can be changed or removed here."))
