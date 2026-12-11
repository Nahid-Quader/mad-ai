# MAD AI (Machine AI Diagnostics): Phase 1 prototype

A phone-friendly assistant that helps elevator technicians in Bangladesh find and fix faults.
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
cp .env.example .env          # add your Claude API key, or set MOCK_AI=1 for free fake answers
python -m uvicorn app.main:app --reload
```
Open http://localhost:8000. Admin page: `/admin?code=<ADMIN_CODE>`.

### Demo on phones from a Windows laptop
Double-click `START_DEMO.bat`. It installs Python and the packages if needed, starts the app, and
opens a secure public link (Cloudflare Quick Tunnel, no account needed) with a QR code to scan. On
Linux or Mac run `python scripts/start_demo.py`. To build a ready-to-run zip for a client, with their
API key, run `python scripts/make_client_zip.py`. The zip holds only what the client needs, with the
Bangla step-by-step guide (`docs/client-guide/`) at the top as `HOW_TO_USE.html`.

## Adding a manual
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

## Testing
- `MOCK_AI=1` gives free fake answers, for checking the screens.
- `python scripts/run_tests.py` runs every case in `tests/cases.json` through the real AI. It writes a
  report with automatic checks and each answer, to `tests/results/`. It costs about 5 US cents for 28 cases.
- Test cases can be collected from technicians with the form in `docs/testcase-collector/`.

## Layout
| Path | What |
|---|---|
| `app/main.py` | Web routes: equipment, cases, messages with photos, summary, feedback, admin |
| `app/ai.py` | All AI calls: topic check, diagnosis with manual look-ups, case summary |
| `app/prompts.py` | The AI's instructions (language, diagnosis steps, evidence labels, safety, reply format) |
| `app/manuals.py` | Reads `manuals/`, page search, page pictures and highlights |
| `app/db.py` | SQLite storage (`data/mad_ai.sqlite3`) |
| `static/` | The phone web app (plain HTML, CSS and JavaScript, no build step) |
| `scripts/` | Manual preparation, test runner, demo launcher, client package |
| `docs/` | Product brief, build plan, client guide, test-case form |

## Status
Phase 1 proof of concept. Built with FastAPI, SQLite and the Claude API (Claude Haiku 5.5 by default).
See [docs/PHASE1_BRIEF.md](docs/PHASE1_BRIEF.md) for the scope and [docs/BUILD_PLAN.md](docs/BUILD_PLAN.md)
for what is done and what is next. The AI can be wrong: technicians must always follow their training
and safety rules.
