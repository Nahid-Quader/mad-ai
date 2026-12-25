"""Continue with Google / Microsoft / Meta (Facebook).

A button shows only when its keys are in .env (GOOGLE_CLIENT_ID and _SECRET, ...); the person who
runs MAD AI registers the app once with each company, with the return address
<link>/auth/<google|microsoft|meta>/callback. Name and email come from the company; MAD AI never
sees that password and keeps no key to the person's account there.

Whose email is it? Only Google tells us that it checked the address. Microsoft and Meta can hand
over an address nobody checked, so theirs is treated like a typed one: it never opens an account
that already exists, and it is checked by email when MAD AI can send email.
"""

import base64
import hashlib
import json
import secrets
import urllib.error
import urllib.parse
import urllib.request

from fastapi import APIRouter, Request
from fastapi.responses import RedirectResponse

from . import accounts, config, db, i18n

router = APIRouter()

PROVIDERS = {
    "google": {
        "name": "Google", "scope": "openid email profile",
        "auth": "https://accounts.google.com/o/oauth2/v2/auth",
        "token": "https://oauth2.googleapis.com/token",
        "user": "https://openidconnect.googleapis.com/v1/userinfo",
    },
    "microsoft": {
        "name": "Microsoft", "scope": "openid email profile",
        "auth": "https://login.microsoftonline.com/common/oauth2/v2.0/authorize",
        "token": "https://login.microsoftonline.com/common/oauth2/v2.0/token",
        "user": "https://graph.microsoft.com/oidc/userinfo",
    },
    "meta": {
        "name": "Facebook", "scope": "public_profile,email",
        "auth": "https://www.facebook.com/v23.0/dialog/oauth",
        "token": "https://graph.facebook.com/v23.0/oauth/access_token",
        "user": "https://graph.facebook.com/v23.0/me?fields=id,name,email",
    },
}
COOKIE = "madai_oauth"  # ties the answer from the company to the phone that asked


def available():
    """The buttons to show: [{"id", "name"}]."""
    return [{"id": k, "name": p["name"]} for k, p in PROVIDERS.items() if all(config.SOCIAL.get(k, ("", "")))]


def _back(note=""):
    response = RedirectResponse("/" + (f"#msg={note}" if note else ""), status_code=303)
    response.delete_cookie(COOKIE, path="/auth")
    return response


def _json(url, form=None, token=""):
    data = urllib.parse.urlencode(form).encode() if form else None
    headers = {"Accept": "application/json", "User-Agent": "MAD-AI"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    with urllib.request.urlopen(urllib.request.Request(url, data=data, headers=headers), timeout=20) as r:
        return json.loads(r.read())


@router.get("/auth/{provider}")
def start(provider: str, request: Request):
    if provider not in {p["id"] for p in available()}:
        return _back("social-failed")
    base = accounts.public_url(request)
    if urllib.parse.urlsplit(base).netloc != request.url.netloc:
        # Opened under another address (localhost): the company answers only to the public one.
        return RedirectResponse(f"{base}/auth/{provider}", status_code=303)
    p = PROVIDERS[provider]
    state, verifier = secrets.token_urlsafe(24), secrets.token_urlsafe(48)
    q = {"client_id": config.SOCIAL[provider][0], "redirect_uri": f"{base}/auth/{provider}/callback",
         "response_type": "code", "scope": p["scope"], "state": state,
         "code_challenge": base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).decode().rstrip("="),
         "code_challenge_method": "S256"}
    if provider != "meta":
        q["prompt"] = "select_account"  # shared phones: ask which account
    response = RedirectResponse(p["auth"] + "?" + urllib.parse.urlencode(q), status_code=303)
    response.set_cookie(COOKIE, f"{provider}.{state}.{verifier}", max_age=600, httponly=True, samesite="lax",
                        secure=request.url.scheme == "https", path="/auth")
    return response


@router.get("/auth/{provider}/callback")
def callback(provider: str, request: Request, code: str = "", state: str = ""):
    kept = (request.cookies.get(COOKIE) or "..").split(".")
    if (provider not in {p["id"] for p in available()} or not code or len(kept) != 3 or kept[0] != provider
            or not state or not secrets.compare_digest(kept[1], state)):
        return _back("social-failed")  # also when the person pressed Cancel
    p, (client_id, secret) = PROVIDERS[provider], config.SOCIAL[provider]
    try:
        got = _json(p["token"], {
            "client_id": client_id, "client_secret": secret, "code": code, "grant_type": "authorization_code",
            "redirect_uri": f"{accounts.public_url(request)}/auth/{provider}/callback", "code_verifier": kept[2]})
        who = _json(p["user"], token=got["access_token"])
        subject = str(who.get("sub") or who["id"])
    except (OSError, ValueError, KeyError) as e:
        print(f"{provider} login failed: {type(e).__name__}: {e}")
        return _back("social-failed")
    email = accounts.email_key(who.get("email") or "")
    checked = provider == "google" and who.get("email_verified") in (True, "true")
    user, note = _account(provider, subject, email, checked, str(who.get("name") or ""), request)
    if note:
        return _back(note)
    note = {"unverified": "verify", "new": "waiting", "suspended": "off"}.get(user["status"], "")
    response = _back(note)
    if user["status"] == "active":
        accounts.start_session(request, response, user)
    return response


def _account(provider, subject, email, checked, name, request):
    """(the MAD AI account of this Google / Microsoft / Facebook person, or a note why not)."""
    with db.connect() as c:
        row = c.execute("SELECT user_id FROM identities WHERE provider = ? AND subject = ?",
                        (provider, subject)).fetchone()
    if row:
        user = accounts.get_user(row["user_id"])
        if user["status"] == "unverified":
            accounts.send_verify_link(user, request)
        return user, ""
    if not accounts.valid_email(email):
        return None, "no-email"  # Facebook accounts made with a phone number have none
    user = accounts.find_user(email)
    if user and not checked:
        return None, "exists"
    waited = bool(user) and user["status"] == "unverified"
    if user:
        accounts.forget_strangers(user)
    if not user:
        if accounts.too_many_new(request):
            return None, "later"
        status = "new" if checked or not accounts.mailer.configured() else "unverified"
        user = accounts.get_user(accounts.add_user(name or email.split("@")[0], email, "", status=status,
                                                   country="", language=i18n.lang()))
        accounts.log(None, f"account created with {PROVIDERS[provider]['name']}", email, user["name"])
        if status == "new":
            accounts.tell_admins(user, request)
        else:
            accounts.send_verify_link(user, request)
    with db.connect() as c:
        c.execute("INSERT INTO identities (provider, subject, user_id, created_at) VALUES (?, ?, ?, ?)",
                  (provider, subject, user["id"], accounts._now()))
        if checked:
            c.execute("UPDATE users SET email_verified = 1,"
                      " status = CASE status WHEN 'unverified' THEN 'new' ELSE status END WHERE id = ?", (user["id"],))
    if waited:  # Google has just proved the address of an account that waited for our email link
        accounts.tell_admins(user, request)
    return accounts.get_user(user["id"]), ""
