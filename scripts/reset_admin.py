"""The only admin forgot the password: make a new temporary one, on the server computer itself.

Usage (from the mad-ai folder; the app may be running):
    .venv/bin/python scripts/reset_admin.py                    # the first admin account
    .venv/bin/python scripts/reset_admin.py name@example.com   # another account: it becomes an admin

Windows: .venv\\Scripts\\python.exe scripts\\reset_admin.py
Log in with the password it shows; the app then asks for a new one.
"""

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app import accounts, db  # noqa: E402


def main():
    if len(sys.argv) > 2 or sys.argv[1:] in (["-h"], ["--help"]):
        sys.exit(__doc__)
    db.init()
    login = sys.argv[1] if len(sys.argv) == 2 else accounts.first_admin_login()
    if login != "admin" and not accounts.find_user(login):
        sys.exit(f"There is no account {login}.")
    print(f"Login: {accounts.email_key(login)}\nTemporary password: {accounts.give_admin_password(login)}")


if __name__ == "__main__":
    main()
