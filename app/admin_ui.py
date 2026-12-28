"""The frame around every admin page: top bar with a back arrow, menu, cards, messages.

Phone: the four main pages at the bottom, the rest on the overview page. Computer: everything in a
menu on the left. Looks: static/admin.css. Behaviour (own "are you sure?" window, the phone's back
button, tables as cards on a phone): static/admin.js.
"""

import html

from fastapi.responses import HTMLResponse

from . import config, db
from .i18n import lang, t

e = lambda v: html.escape(str(v if v is not None else ""))

# Line icons, 24 x 24
ICONS = {
    "home": "M3 11.5 12 4l9 7.5M5.5 9.7V20h13V9.7M10 20v-5.5h4V20",
    "users": "M9 11a3.5 3.5 0 1 0 0-7 3.5 3.5 0 0 0 0 7ZM2.5 20c0-3.6 2.9-6 6.5-6s6.5 2.4 6.5 6M16 4.4a3.5 3.5 0 0 1 0 6.4M18 14.4c2.1.8 3.5 2.8 3.5 5.6",
    "cases": "M8 4.5H5.5V20h13V4.5H16M8.5 3h7v3.5h-7ZM8.5 11h7M8.5 15h5",
    "mail": "M3 5.5h18v13H3ZM3.5 6l8.5 7 8.5-7",
    "log": "M12 21a9 9 0 1 0 0-18 9 9 0 0 0 0 18ZM12 7v5.2l3.5 2",
    "data": "M12 3v11M7.5 10 12 14.5 16.5 10M4 16.5V20h16v-3.5",
    "generator": "M13 2.5 5 13.5h6L10.5 21.5 19 10.5h-6Z",
    "search": "M10.5 17a6.5 6.5 0 1 0 0-13 6.5 6.5 0 0 0 0 13ZM15.3 15.3 21 21",
    "back": "M19 12H5M11.5 5.5 5 12l6.5 6.5",
    "next": "m9 5 7 7-7 7",
    "plus": "M12 5v14M5 12h14",
    "check": "m4.5 12.5 5 5 10-11",
    "book": "M5 4.5A1.5 1.5 0 0 1 6.5 3H19v14.5H6.5A1.5 1.5 0 0 0 5 19M5 4.5V19a2 2 0 0 0 2 2h12v-3.5M9 7.5h6",
    "globe": "M12 21a9 9 0 1 0 0-18 9 9 0 0 0 0 18ZM3 12h18M12 3c2.6 2.6 3.8 5.6 3.8 9s-1.2 6.4-3.8 9c-2.6-2.6-3.8-5.6-3.8-9S9.4 5.6 12 3Z",
    "copy": "M8.5 8.5V4H20v11.5h-4.5M4 8.5h11.5V20H4Z",
}


def icon(name):
    return f'<svg class="i" viewBox="0 0 24 24" aria-hidden="true"><path d="{ICONS[name]}"/></svg>'


def sections():
    """[(title, [(key, address, icon, name, what it is for)])]: the menu and the overview page.
    The engineering pages (/admin/components, maintenance, faults, trees, tables, gaps, findings) still open by
    their address but are not in the menu: the client's admin should not see them (Nahid, 25 Dec)."""
    return [
        (t("পরিচালনা", "Manage"), [
            ("users", "/admin/users", "users", t("ইউজার", "Users"), t("অনুমোদন, যোগ, পাসওয়ার্ড", "Approve, add, passwords")),
            ("cases", "/admin/cases", "cases", t("কেস", "Cases"), t("সব কেস, ফলাফল ও মতামত", "All cases, results and feedback")),
            ("units", "/admin/units", "generator", t("জেনারেটর", "Generators"), t("রেকর্ড ও রক্ষণাবেক্ষণ", "Records and maintenance"))]),
        (t("AI-এর জ্ঞান", "What the AI uses"), [
            ("manuals", "/admin/manuals", "book", t("ম্যানুয়াল", "Manuals"), t("আপলোড, যাচাই, চালু ও বন্ধ", "Upload, check, switch on and off")),
            ("sites", "/admin/sites", "globe", t("ওয়েবসাইট", "Websites"), t("যেসব ওয়েবসাইটে AI খুঁজতে পারে", "The websites the AI may search"))]),
        (t("সেটিংস", "Settings"), [
            ("email", "/admin/email", "mail", t("ইমেইল সেটআপ", "Email setup"), t("যে ঠিকানা থেকে MAD AI ইমেইল পাঠায়", "The address MAD AI sends from")),
            ("data", "/admin/data", "data", t("ডেটা ও ব্যাকআপ", "Data and backup"), t("এক্সপোর্ট ও ইমপোর্ট", "Export and import")),
            ("log", "/admin/log", "log", t("কাজের তালিকা", "Action log"), t("কে কখন কী করেছেন", "Who did what, and when"))]),
    ]


def waiting():
    """People who need the admin: new accounts and forgotten passwords."""
    with db.connect() as c:
        return c.execute("SELECT COUNT(*) FROM users WHERE status = 'new'"
                         " OR (status = 'active' AND reset_asked_at != '')").fetchone()[0]


def page(title, body, active="", intro="", back="/admin", action="", done=""):
    """A whole admin page. active: its key in sections(). back: where the arrow (and the phone's back
    button) goes. action: a button beside the title. done: a short "it worked" message."""
    n = waiting()
    count = f'<span class="count">{n}</span>' if n else ""
    link = lambda key, url, ic, name: (f'<a href="{url}"{" class=on aria-current=page" if key == active else ""}>'
                                       f'{icon(ic)}<span>{name}</span>{count if key == "users" else ""}</a>')
    home = ("home", "/admin", "home", t("ওভারভিউ", "Overview"))
    side = link(*home) + "".join(f"<h2>{name}</h2>" + "".join(link(*i[:4]) for i in items) for name, items in sections())
    tabs = link(*home) + link("users", "/admin/users", "users", t("ইউজার", "Users")) + link(
        "cases", "/admin/cases", "cases", t("কেস", "Cases")) + link("email", "/admin/email", "mail", t("ইমেইল", "Email"))
    return HTMLResponse(f"""<!doctype html><html lang="{lang()}"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover"><title>{e(title)} · MAD AI</title>
<link rel="stylesheet" href="/static/admin.css"></head>
<body data-back="{e(back)}" data-ok="{t('হ্যাঁ', 'Yes')}" data-cancel="{t('না', 'Cancel')}">
<header class="top"><a class="back" href="{e(back)}" aria-label="{t('ফিরে যান', 'Back')}">{icon('back')}</a><b>{e(title)}</b>
<a class="toapp" href="/">{t('অ্যাপ', 'App')} {icon('next')}</a></header>
<nav class="side"><a class="logo" href="/admin">MAD AI<small>{t('অ্যাডমিন', 'Admin')}</small></a>{side}<a class="leave" href="/">{icon('back')}<span>{t('অ্যাপে ফিরে যান', 'Back to the app')}</span></a></nav>
<main><div class="head"><h1>{e(title)}</h1>{action}</div>{f'<p class="intro">{intro}</p>' if intro else ''}
{body}{f'<p class="version">MAD AI · {t("ভার্সন", "Version")} {e(config.VERSION)}</p>' if config.VERSION else ''}</main>
<nav class="tabs">{tabs}</nav>
{f'<div class="toast" role="status">{icon("check")}{e(done)}</div>' if done else ''}
<script src="/static/android.js"></script><script src="/static/admin.js"></script></body></html>""")


def chip(text, kind=""):
    """A small coloured label. kind: good, warn, bad, info or "" (grey)."""
    return f'<span class="chip {kind}">{e(text)}</span>'


def note(text, kind="info"):
    return f'<div class="note {kind}">{text}</div>'


def empty(text):
    return f'<div class="empty">{text}</div>'


def filters(items):
    """Filter buttons in a row: [(address, name, number or None, chosen)]."""
    return '<div class="filters">' + "".join(
        f'<a href="{e(url)}"{" class=on" if on else ""}>{e(name)}{f" <i>{n}</i>" if n is not None else ""}</a>'
        for url, name, n, on in items) + "</div>"


def button(url, label, kind="", ask="", **fields):
    """A button that changes something (a small form). ask: the question before it does."""
    hidden = "".join(f'<input type="hidden" name="{e(k)}" value="{e(v)}">' for k, v in fields.items())
    return (f'<form method="post" action="{e(url)}"{f""" data-ask="{e(ask)}" """ if ask else ""}>{hidden}'
            f'<button class="{kind}">{label}</button></form>')


def table(heads, rows, nothing=""):
    """rows: [[cell html, ...]]. On a phone each row becomes a card (static/admin.js)."""
    if not rows:
        return empty(nothing or t("এখানে কিছু নেই।", "Nothing here."))
    return ('<div class="tablebox"><table><thead><tr>' + "".join(f"<th>{h}</th>" for h in heads) + "</tr></thead><tbody>"
            + "".join("<tr>" + "".join(f"<td>{c}</td>" for c in r) + "</tr>" for r in rows) + "</tbody></table></div>")
