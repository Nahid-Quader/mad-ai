"""The app's one language setting: everything on the screen, and the AI, in Bangla or in English.

The phone keeps the choice in a cookie (static/app.js, setLang), so every request, page and error
message knows it. Use t("বাংলা", "English") for each text a person sees; technical terms, fault
codes and part names stay in English in both.
"""

import math
import re
from contextvars import ContextVar
from http.cookies import CookieError, SimpleCookie

COOKIE = "madai_lang"
_lang = ContextVar("lang", default="bn")


def lang():
    """The language of the request being answered: "bn" or "en"."""
    return _lang.get()


def t(bn, en, language=None):
    return en if (language or _lang.get()) == "en" else bn


class LanguageMiddleware:
    """Reads the language cookie before each request."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] == "http":
            raw = dict(scope["headers"]).get(b"cookie", b"").decode("latin-1")
            try:
                morsel = SimpleCookie(raw).get(COOKIE)
            except CookieError:
                morsel = None
            _lang.set("en" if morsel and morsel.value == "en" else "bn")
        await self.app(scope, receive, send)


_NUMBER = re.compile(r"[-+−]?\d[\d,.]*")


def number(text):
    """The number in a typed or spoken answer, or None: '230', '২৩০', '২৩০ ভোল্ট', '9,5', '1,500',
    '১,০০,০০০'. Exactly one number must be in it ('220 or 230' is not an answer)."""
    found = _NUMBER.findall(str(text or ""))
    if len(found) != 1:
        return None
    n = found[0].replace("−", "-").rstrip(".,")
    if re.fullmatch(r"[-+]?\d{1,3}(,\d{2,3})*,\d{3}(\.\d+)?", n):
        n = n.replace(",", "")   # thousands (also 1,00,000)
    else:
        n = n.replace(",", ".")  # a decimal comma
    try:
        value = float(n)         # Python reads the digits of every script, also Bangla
    except ValueError:
        return None
    return value if math.isfinite(value) else None
