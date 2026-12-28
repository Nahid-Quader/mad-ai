# MAD AI (Machine AI Diagnostics): Phase 1 prototype

A phone-friendly assistant that helps elevator technicians find and fix faults. It is made for
technicians in any country; the first release is in Bangladesh.
Technicians describe the problem in Bangla (typed or spoken), add photos, and get short, step-by-step
answers taken from the exact manual of their controller, with tappable page references.

## What it does
- **Diagnosis chat in Bangla.** Technical terms, fault codes and part names stay in English, as in the manual.
- **Answers from the manual.** The AI looks up only the pages it needs. Each step ends with a page
  reference, and tapping it opens the real manual page (Bangla translation or English original)
  with the matching lines highlighted. Page numbers the AI did not actually read are marked as unverified.
- **Engineering knowledge beyond the manual.** When the manual does not cover a situation, the AI still
  helps, and marks those steps as general knowledge.
- **Safety first.** Emergencies get immediate fixed guidance, and requests to bypass safety devices or
  work live are refused. A red emergency button works without the AI.
- **Stays on topic.** A small pre-check blocks unrelated questions (religion, politics, ...) before
  the main AI is called.
- **Photos and voice.** Photo upload (shrunk on the phone), Bangla voice input and read-aloud through
  the phone's own speech features.
- **Case records.** Case summary at the end, technician feedback, and an admin page with CSV download.

## Run it
Python 3.11+.
```
pip install -r requirements.txt
cp .env.example .env          # add your Anthropic API key, or set MOCK_AI=1 for free fake answers
python -m uvicorn app.main:app --reload
```
Open http://localhost:8000. Everyone logs in with their own account. At the first start the account
`admin` is made; its password is in `data/first_admin_password.txt` until it is changed (at the first login the admin gives an email address too). Admins find
users, cases and the review pages under ⋮ → Admin. Forgotten admin password:
`python scripts/reset_admin.py`.

### Demo on phones from a Windows laptop
Double-click `START_DEMO.bat`. It installs Python and the packages if needed, starts the app, and
opens a secure public link (Cloudflare Quick Tunnel, no account needed) with a QR code to scan. On
Linux or Mac run `python scripts/start_demo.py`. To build a ready-to-run zip for a client, with their
API key, run `python scripts/make_client_zip.py` (the version in its name comes from the file `VERSION`). The zip holds only what the client needs, with the
Bangla step-by-step guide (`docs/client-guide/`) at the top as `HOW_TO_USE.html`.

### Android app
`python3 scripts/build_apk.py` builds `../mad-ai.apk` for this computer (with `ask` or an address: `../mad-ai-client_<version>.apk` for a client). It contains the link of this computer
(the app can change it). Tools needed and details: `android/README.md`. Keep a copy of `data/android/` (the signing key).

## Adding a manual
**In the app (the normal way):** log in as admin, ⋮ → Admin → Manuals → Add a manual. Choose the file, wait a few minutes, check
the result, press **Use this manual**. It costs about 2 to 15 US cents, depending on the fault table.
Uploads are kept in the data folder (`data/manuals/`). Free test: `python scripts/test_manuals.py`.

**By hand (manuals that come with the package):**

Manuals are not in this repository (they belong to their manufacturers). For each controller model:
1. Create `manuals/<short-id>/` with the PDF and an `equipment.json`:
   ```json
   {"name": "Brand Model X controller", "category": "Elevator controller", "brand": "Brand", "model": "Model X"}
   ```
2. Run `python scripts/prepare_manual.py manuals/<short-id>/<file>.pdf`. This extracts the text per page
   and the table of contents. Equipment without a prepared manual does not appear in the app.
3. For tappable page pictures, run `python scripts/prepare_page_images.py manuals/<short-id>/<file>.pdf`
   for each PDF. To link a Bangla translation (same page numbers), add it to `equipment.json` as
   `"bangla_manual": {"<english>.pdf": "<bangla>.pdf"}` and run the page-picture script on it too.
4. Make the fault code list and the knowledge tables from the manual (a few US cents each):
   `python scripts/extract_fault_codes.py manuals/<short-id>/<file>.manual.json --pages <first>-<last>`
   (the pages of the fault table), then `python scripts/extract_knowledge.py manuals/<short-id>/<file>.manual.json`.
   Check the lists on the admin pages (`/admin/faults`, `/admin/tables`). Optional: the manufacturer's
   support address as `"support_email"` in `equipment.json` (used in the manufacturer email draft).

## Testing
- `MOCK_AI=1` gives free fake answers, for checking the screens (add `PRACTICE=1` so they do not go
  into the real database).
- `PRACTICE=1` uses the real AI with a separate practice database (`data/practice/`): trying things
  out never sets the saved start of a fault in the real database.
- `python scripts/run_tests.py` runs every case in `tests/cases.json` through the real AI, in a
  throw-away database. It writes a report with automatic checks and each answer, to `tests/results/`.
  It costs about 12 US cents for 30 cases. `--only tc-01 --repeat 5` checks that the same fault
  starts with the same questions every time.
- Test cases can be collected from technicians with the form in `docs/testcase-collector/`.

## Layout
| Path | What |
|---|---|
| `app/main.py` | Web routes: equipment, cases, messages with photos, summary, feedback, admin |
| `app/accounts.py` | Accounts: login, create account, passwords, the admin's user page and action log |
| `app/admin_ui.py`, `static/admin.*` | The frame, menu and look of all admin pages |
| `app/mailer.py`, `app/email_setup.py`, `app/social.py` | Emails, the admin's email setup page, and Google / Microsoft / Facebook login (setup: `docs/LOGIN_SETUP.md`) |
| `app/i18n.py` | The app's one language setting (Bangla / English), reading numbers in Bangla digits |
| `app/ai.py` | All AI calls: topic + fault code check, diagnosis with look-ups (JSON reply), summary, cause matching, internet search, manufacturer email |
| `app/engine.py` | Runs a case through the owner's workflow: state note, rule checks, trees, tap answers, learning |
| `app/knowledge.py` | Workflow files, fault code lists, knowledge tables, name groups, knowledge search |
| `workflows/` | The owner's workflows, one file per version (see `workflows/README.md`) |
| `app/prompts.py` | The AI's instructions (language, diagnosis steps, evidence labels, safety, reply format) |
| `app/manuals.py` | Reads `manuals/`, page search, page pictures and highlights |
| `app/uploads.py`, `app/manual_admin.py` | Manuals uploaded by an admin: background work and pages |
| `app/documents.py`, `app/extraction.py` | Reading PDF / Word / photos; the AI steps that copy fault codes and tables |
| `app/sites.py` | The approved websites for the internet search, and their admin page |
| `app/db.py` | SQLite storage (`data/mad_ai.sqlite3`): cases, messages, case state, evidence, trees, experience, knowledge |
| `static/` | The phone web app (plain HTML, CSS and JavaScript, no build step) |
| `scripts/` | Manual preparation, test runner, demo launcher, client package |
| `docs/` | Product brief, build plan, client guide, test-case form |

## Status
Phase 1 proof of concept. Built with FastAPI, SQLite and the Anthropic API (Haiku 5.5 by default).
See [docs/PHASE1_BRIEF.md](docs/PHASE1_BRIEF.md) for the scope and [docs/BUILD_PLAN.md](docs/BUILD_PLAN.md)
for what is done and what is next. The AI can be wrong: technicians must always follow their training
and safety rules.
