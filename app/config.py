"""All settings come from environment variables (or a .env file), so nothing
needs to change in the code to switch models."""

import os
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
load_dotenv(ROOT / ".env")

# The version people see, e.g. "1.0 Beta 1": Nahid decides it, scripts/make_client_zip.py uses it for the zip.
VERSION = (ROOT / "VERSION").read_text(encoding="utf-8").strip() if (ROOT / "VERSION").exists() else ""

# Models: Haiku for everything in the prototype (cheapest; good at finding facts in the manual).
# Switch diagnosis to claude-sonnet-5-5 in .env if Bangla quality or drawing reading is not good enough.
DIAGNOSIS_MODEL = os.getenv("DIAGNOSIS_MODEL", "claude-haiku-5-5")
SUMMARY_MODEL = os.getenv("SUMMARY_MODEL", "claude-haiku-5-5")
# The second look at pages of an uploaded manual that the summary model could not copy cleanly (app/extraction.py).
CHECK_MODEL = os.getenv("CHECK_MODEL", "claude-sonnet-5-5")
# How hard the diagnosis model thinks: low, medium, high. Higher = slower and costlier.
DIAGNOSIS_EFFORT = os.getenv("DIAGNOSIS_EFFORT", "high")

# PRACTICE=1: the real AI, but every case, answer and saved problem tree goes into a separate
# practice database (data/practice/). Trying things out then never sets the standard start of a
# fault in the real database. Delete the data/practice folder to start practice afresh.
PRACTICE = os.getenv("PRACTICE", "0") == "1"

# MAD AI is for technicians in any country; the first release is in Bangladesh. The country this
# server is set up for and its emergency phone number (shown on the red emergency button and given
# by the AI in an emergency). Change both when the app is set up for another country.
COUNTRY = os.getenv("COUNTRY", "Bangladesh").strip() or "Bangladesh"
EMERGENCY_NUMBER = os.getenv("EMERGENCY_NUMBER", "999").strip() or "999"

# Where manuals and the database live. The client's package keeps its data in "MAD AI data" in the user's
# own folder (DATA_DIR=~/MAD AI data), so a new version in a new folder finds it (scripts/old_version.py).
MANUALS_DIR = Path(os.getenv("MANUALS_DIR", ROOT / "manuals"))
# DATA_DIR=data (a copy made by scripts/portable.py) = inside this folder, wherever it lies.
DATA_DIR = ROOT / Path(os.getenv("DATA_DIR", ROOT / "data" / "practice" if PRACTICE else ROOT / "data")).expanduser()
DB_PATH = DATA_DIR / "mad_ai.sqlite3"

# The address people open MAD AI with (https://...). It goes into email links and into the Google /
# Microsoft / Meta logins. Empty: scripts/start_demo.py writes the link it opened into
# data/public_url.txt, and without that file the address of the request is used.
PUBLIC_URL = os.getenv("PUBLIC_URL", "").strip().rstrip("/")

# Email for account checks and forgotten passwords. Normally entered by an admin on /admin/email
# (kept in the data folder, counts before these lines). Free with a Gmail account and an
# "app password". Empty: no emails, the admin does it by hand.
SMTP_HOST = os.getenv("SMTP_HOST", "").strip()
SMTP_PORT = int(os.getenv("SMTP_PORT", "587").strip() or 587)
SMTP_USER = os.getenv("SMTP_USER", "").strip()
SMTP_PASSWORD = os.getenv("SMTP_PASSWORD", "").strip()
if SMTP_HOST == "smtp.gmail.com":
    SMTP_PASSWORD = SMTP_PASSWORD.replace(" ", "")  # Google shows it in groups of four
SMTP_FROM = os.getenv("SMTP_FROM", "").strip() or SMTP_USER

# "Continue with ..." buttons (app/social.py): shown only when both values are there.
SOCIAL = {
    "google": (os.getenv("GOOGLE_CLIENT_ID", "").strip(), os.getenv("GOOGLE_CLIENT_SECRET", "").strip()),
    "microsoft": (os.getenv("MICROSOFT_CLIENT_ID", "").strip(), os.getenv("MICROSOFT_CLIENT_SECRET", "").strip()),
    "meta": (os.getenv("META_APP_ID", "").strip(), os.getenv("META_APP_SECRET", "").strip()),
}

# Topic check before each technician message: a tiny Haiku call that blocks off-topic messages
# (religion, politics, ...) so the full diagnosis call (manual, history) is never made for them.
# 0 = turn the check off.
TOPIC_CHECK = os.getenv("TOPIC_CHECK", "1") == "1"
TOPIC_MODEL = os.getenv("TOPIC_MODEL", "claude-haiku-5-5")

# Internet search, the last resort (client's Module 1): only when a fix failed and most of the
# problem tree is ruled out, when the technician asks for it, or for a general question that
# nothing else answers. Only these sites (comma separated), at most 3 searches per use and 2 uses
# per case. About 1 US cent per search. 0 = off.
INTERNET_SEARCH = os.getenv("INTERNET_SEARCH", "1") == "1"
INTERNET_SITES = [s.strip() for s in os.getenv(
    "INTERNET_SITES",
    "elevatorworld.com,eng-tips.com,electrical-engineering-portal.com,electronics.stackexchange.com,"
    "plctalk.net,manualslib.com,megmeet.com,inovance.com").split(",") if s.strip()]
INTERNET_USES_PER_CASE = 2

# How the manufacturer support email is signed (client's document, Module 1, stage 11).
# Empty = the technician's name from the case and "[please fill in: company and phone]": MAD AI is
# for any user and company, not one company (Nahid, 15 Dec).
ESCALATION_SIGNATURE = os.getenv("ESCALATION_SIGNATURE", "").strip().replace("\\n", "\n")

# MOCK_AI=1 answers with canned text instead of calling the AI (no cost, for testing the screens).
MOCK_AI = os.getenv("MOCK_AI", "0") == "1"

MAX_PHOTOS_PER_MESSAGE = 4
MAX_PHOTO_BYTES = 5 * 1024 * 1024
