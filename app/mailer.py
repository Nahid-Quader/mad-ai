"""Sends the few emails accounts need (check an address, reset a password, account approved).

Free with an ordinary mail account over SMTP, for example Gmail with an "app password". An admin
enters it on /admin/email (app/email_setup.py); it is kept in data/email_settings.json on this
computer. Without that file the SMTP_... lines of .env count. Without both no email is sent and
the admin does the same by hand.
"""

import html
import json
import os
import smtplib
import ssl
import threading
from email.message import EmailMessage
from email.utils import formataddr

from . import config


def _file():
    return config.DATA_DIR / "email_settings.json"


def settings():
    """{"host", "port", "user", "password", "from"} of the mail account in use, or None."""
    try:
        return json.loads(_file().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        pass
    if config.SMTP_HOST and config.SMTP_FROM:
        return {"host": config.SMTP_HOST, "port": config.SMTP_PORT, "user": config.SMTP_USER,
                "password": config.SMTP_PASSWORD, "from": config.SMTP_FROM}
    return None


def save(new):
    """Keep the settings an admin entered (None: forget them)."""
    path = _file()
    path.unlink(missing_ok=True)
    if new:
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)  # only this computer's user reads it
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(new, f)


def configured():
    return settings() is not None


def _as_page(text, button):
    """The same email with a real button: the paragraph that is a link becomes `button`."""
    parts = []
    for p in text.split("\n\n"):
        if p.startswith("http") and " " not in p and button:
            parts.append(f'<p style="margin:24px 0"><a href="{html.escape(p)}" style="background:#1565c0;color:#ffffff;'
                         'text-decoration:none;font-weight:bold;padding:13px 24px;border-radius:10px;display:inline-block">'
                         f'{html.escape(button)}</a></p>')
        elif p != "MAD AI":
            parts.append("<p>" + html.escape(p).replace("\n", "<br>") + "</p>")
    return ('<div style="background:#f3f5f7;padding:24px 12px;font:16px/1.55 Arial,sans-serif;color:#1d232a">'
            '<div style="max-width:480px;margin:0 auto;background:#ffffff;border:1px solid #dfe5ea;border-radius:14px;padding:22px 24px">'
            f'<div style="font-size:26px;font-weight:bold;color:#1565c0;margin-bottom:8px">MAD AI</div>{"".join(parts)}</div></div>')


def send(to, subject, text, account=None, button=""):
    """Send now; raises OSError or smtplib.SMTPException when it did not work. account: try these
    settings instead of the saved ones. button: the words on the button for the link in the text."""
    s = account or settings()
    if not s:
        raise OSError("email is not set up")
    msg = EmailMessage()
    msg["From"] = formataddr(("MAD AI", s["from"]))
    msg["To"] = to
    msg["Subject"] = subject
    msg.set_content(text)
    msg.add_alternative(_as_page(text, button), subtype="html")
    tls = ssl.create_default_context()
    local = s["host"] in ("127.0.0.1", "localhost")  # tests, or a mail program on this computer
    if s["port"] == 465:
        server = smtplib.SMTP_SSL(s["host"], s["port"], timeout=20, context=tls)
    else:
        server = smtplib.SMTP(s["host"], s["port"], timeout=20)
    with server:
        if s["port"] != 465 and not local:
            server.starttls(context=tls)  # never the password over an open line
        if s["user"] and s["password"]:
            server.login(s["user"], s["password"])
        server.send_message(msg)


def send_later(to, subject, text, on_error=None, button=""):
    """Send without keeping the person waiting."""
    def work():
        try:
            send(to, subject, text, button=button)
        except (OSError, smtplib.SMTPException) as e:
            print(f"email was not sent: {type(e).__name__}: {e}")
            if on_error:
                on_error()
    threading.Thread(target=work, daemon=True).start()
