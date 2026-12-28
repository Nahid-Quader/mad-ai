# MAD AI prototype: project notes for the AI coding assistant

## What this is
MAD AI (Machine AI Diagnostics) is an AI assistant that helps field technicians diagnose and
repair equipment, starting with elevators (lifts). It is for **any country**; the first release is
in Bangladesh (Nahid, 2026-12-14), and for **any user and company**, not only the client's business (Nahid,
2026-12-15): no company names or company-specific defaults in the app. Never write Bangladesh-only assumptions into the app: the
server's country and emergency number are settings (`COUNTRY`, `EMERGENCY_NUMBER`, default
Bangladesh / 999; later they come from the user's country, see `docs/PLAN_V3_MODULES.md`), and internet searches (the app's, and our own research for manuals and parts)
use sources from any country. This folder is the **Phase 1
prototype**: a phone-friendly web app on the Anthropic API. It is a proof of concept, not the
product described in the full "MAD AI Version 6.0" specification (which wants offline,
on-device AI; that comes much later).

Modules (Generator next, more later) and the language choice are planned in
`docs/PLAN_V3_MODULES.md`.

Read `docs/PHASE1_BRIEF.md` for what Phase 1 must do and `docs/BUILD_PLAN.md` for what is done
and what is next.
The client's new requirements (version 2, December 2026) are planned in `docs/PLAN_V2.md`:
workflows, problem trees and cross-controller knowledge (Module 1, being built first).

## Who you are working with
- The owner (Nahid) is **not a programmer**. Explain every step in plain language, give exact
  commands to copy, and say what they should see. Avoid jargon or explain it in one line.
- Team of 2, very little time, **no budget** beyond small Anthropic API usage fees. Prefer the
  simplest solution that works. Do not add frameworks, build tools, databases or paid services
  without asking.
- Keep it **free-hosting friendly** (one small Python process, SQLite, no background workers).

## Stack (keep it)
- Python 3.11+, FastAPI, SQLite (`data/mad_ai.sqlite3`), Anthropic Python SDK (`anthropic`).
- Front end: plain HTML/CSS/JavaScript in `static/`, no build step, no npm.
- Settings come from `.env` (see `.env.example`). Never hard-code or commit API keys.

## Layout
- Modules (version 3 plan, `docs/PLAN_V3_MODULES.md`): Elevator (lift) and Generator. `app/modules.py`
  reads `modules/<id>/module.json` (names, workflow kinds, emergency text, internet sites) and the
  module's own instruction files (`prompt.md`, `topic.md`, `internet.md`, `summary.md`,
  `escalation.md`, `match_cause.md`). The lift keeps its instructions in `app/prompts.py` and its
  workflows in `workflows/` (keep them word for word unless a lift change is wanted); other modules
  have `modules/<id>/workflows/`. `cases`, `experience`, `knowledge` have a `module` column; other
  modules' fault ids start with `<module>:`. `equipment.json` `"module"` (lift if missing),
  `"general": true` = an "any make" entry without its own manual (`manuals/generator-any/`).
- Numbered machines (G2): `module.json` `"units"` (generator: Product Number, optional since 22 Dec: without it no record, no maintenance, no machine history; the app note says so). Table `units`
  (record JSON, each field with its source form / technician), `cases.unit_id`. Record fields in
  `modules/<id>/record.json`, brand suggestions in `catalog.json` (edit freely). The AI gets the
  record and the machine's earlier cases; it saves facts with `record_updates` (never over the form).
- Generator knowledge (G6-G9): component records `modules/generator/components/*.json` (drafted by
  `scripts/draft_components.py`, reviewed on `/admin/components`, found by `search_knowledge`);
  part manuals matched to the record (`equipment.json` "component" + "match", `manuals.case_ids`,
  `docs/GENERATOR_MANUALS.md`); `missing_info` → `/admin/gaps`; case statuses + "tested after the
  repair" (`feedback.status/verified`); printable report `app/report.py`.
- Preventive maintenance (M1-M6): schedules `modules/generator/maintenance/*.json` (from manuals by
  `scripts/extract_maintenance.py`, never invented; review `/admin/maintenance`), `service_log`,
  due list `app/maintenance.py` ("whichever comes first"), the 🔧 window on the start screen, the
  AI's first note lists overdue items.
- `app/main.py`: web routes (equipment, cases, messages with photos, close + summary, feedback, admin).
- `app/accounts.py`: accounts, login, the admin's user page and action log. `app/mailer.py`: emails;
  `app/email_setup.py`: the admin page where the client enters the sending account.
  `app/admin_ui.py` + `static/admin.css` / `admin.js`: the frame, menu and pieces of every admin page (`page`, `table`,
  `filters`, `button`, `chip`...). A new admin page goes into `sections()`; no inline styles.
  The engineering review pages are left out of the menu on purpose (Nahid, 25 Dec), they open by address.
  `app/social.py`: Google / Microsoft / Facebook login. `app/i18n.py`: language and number reading.
- After any change to `TURN_SCHEMA` run real cases of both modules (`scripts/run_tests.py --only tc-01 tg-01`): the AI
  service refuses a format that is too big, and MOCK_AI does not show it.
- `app/ai.py`: all AI calls. Diagnosis turn (with the manual look-up loop; the reply is JSON,
  `TURN_SCHEMA`), topic + fault code check, case summary. Turns page marks into page references.
- `app/situation.py`: the elevator's question before the chat (new installation / first-time / after another error,
  with the earlier parameter changes); kept in `cases.situation`, given to the AI in the first state note.
- `app/engine.py`: runs a case through the owner's workflow (version 2, Step 2): state note before
  each AI call, rule checks, evidence, saved trees, opening questions, tap answers.
- `app/prompts.py`: the AI's instructions (Bangla-first, diagnosis workflow, evidence labels, safety rules).
- `app/manuals.py`: reads the pluggable `manuals/` folder; keyword page search for the AI's tools.
- `app/db.py`: SQLite tables `cases`, `messages` (`hidden` = sent to the AI, not shown; `local` = shown,
  never sent; `meta` = the ask shown with it), `feedback`, `ratings` (old 👍/👎 data only), `workflows`
  (every version of every workflow; never changed or deleted, one active per kind), `case_state`
  (workflow, stage, the case's tree, the ask on screen and the queue), `evidence` (only ever added to),
  `trees` (saved problem trees per shared fault name, versioned; `/admin/trees` shows them and can
  switch a bad version off) and `experience` (what each finished case found and whether it was solved).
- `app/knowledge.py`: loads `workflows/*.vN.md` into the database at start-up; reads the fault code lists.
- `workflows/`: the owner's workflows (version 2 plan, Module 1). To change one, add the next version file
  (see `workflows/README.md`). Not shown on the admin page (owner's decision); `/admin/faults` lists the fault codes.
- `static/`: the phone web app (`index.html`, `app.js`, `style.css`).
- `manuals/<equipment-id>/equipment.json` + PDF + `.manual.json`: one folder per equipment model.
  `.faults.json`: the manual's fault codes with causes, solutions and a shared fault name (concept),
  made by `scripts/extract_fault_codes.py <manual.json> --pages <fault table pages>`.
  `.knowledge.json`: parts, physical / electrical rows and name groups (aliases), made by
  `scripts/extract_knowledge.py <manual.json>`; loaded into the knowledge tables at start-up.
  New manual: prepare_manual.py -> extract_fault_codes.py -> extract_knowledge.py -> prepare_page_images.py.
- Uploaded manuals (Nahid 25 Dec, admin only): `app/uploads.py` (states, background worker) + `app/manual_admin.py` (pages) keep each
  one in `DATA_DIR/manuals/up-…/`, the same files as above plus `upload.json`. **`equipment.json` exists only while an admin
  has it in use**: never create it earlier, and never show or use unclear codes. `app/documents.py` reads PDF / Word / photos;
  `app/extraction.py` holds all AI steps, for uploads and scripts alike (Haiku first, `CHECK_MODEL` only for doubtful parts;
  its answer counts only when no text is lost). After changes run `scripts/test_manuals.py` (free), and one real manual.
- `scripts/make_sample_manual.py`: remakes the fictional sample manual (removed from `manuals/`; only for testing).
- `scripts/prepare_manual.py`: turns a PDF manual into `<name>.manual.json` (text per page + table of
  contents). Required: equipment without a prepared manual does not appear in the app.

## How the AI part works
- Diagnosis model: `DIAGNOSIS_MODEL` (default `claude-haiku-5-5`: the prototype is built Haiku-first for cost;
  `claude-sonnet-5-5` is the upgrade path), effort `DIAGNOSIS_EFFORT` (default `high`: clearly better multi-step reasoning on Haiku for about 0.05 US cents more per answer).
- Small jobs (case summary): `SUMMARY_MODEL` (default `claude-haiku-5-5`).
- The whole manual is NEVER sent (a 300-page manual costs too much per message). Each turn sends:
  the fixed system prompt, two tools (`search_manual`, `read_pages`), a short header in front of
  the first technician message (equipment, site, the manual's table of contents), then the whole
  conversation. The AI searches the pages with English keywords and reads only the pages it needs
  (usually 2-6), up to 5 look-up rounds per message, then answers. Pages arrive as `search_result`
  blocks with API citations OFF (with them on, the AI copies English manual sentences).
- No manual references in normal answers (client's request): the AI reasons as an engineer and uses
  the manual silently for this machine's facts. Only when the technician asks where something is
  written does it write `[পৃষ্ঠা N]`; `ai._page_refs` keeps only pages it really opened with
  `read_pages` (others become "যাচাই হয়নি") and turns them into tappable numbered references.
- Technicians tap a reference to see the real page: `scripts/prepare_page_images.py` makes page
  pictures + line positions; `equipment.json` `bangla_manual` links the Bangla translation (same page
  numbers). `manuals.highlight` marks the lines that best match the step (free word match, no AI).
- The app is the conductor, the AI the engineer (version 2, `docs/PLAN_V2.md` 1.3). The system prompt
  is `prompts.diagnosis_system()`: fixed instructions + the owner's workflows in the versions the case
  started with. Before each AI call `engine` adds a `role: "system"` state note (workflow, stage, the
  manual's fault entry from `.faults.json`, the saved tree and its opening questions, cause statuses).
  The AI answers only with JSON (`ai.TURN_SCHEMA`, structured output): workflow, stage, recorded facts,
  tree_new / tree_status, a short `say`, the fault's `opening` questions and an ordered `asks` list
  (each with answer type, options, `with_previous`, how-to-check, "call me back if" condition, why, cause ids). The app checks the rules (tree
  first, cause before repair; one retry with the rule named), saves the first tree of a fault, shows
  the not-yet-answered opening questions itself in the saved order (same fault, same start), then the
  a solution (stage repair / verify): all steps + the `verify` test on one card (`engine._as_solution` sees to the
  lockout step and the test; never weaken that), ended by `engine.handle_result` (solved / not_solved, at most
  `ATTEMPTS_MAX` / new_error). Otherwise
  asks: one alone, or up to `engine.CARD_MAX` on one card (`engine.card`: asks marked `with_previous`; checks with
  the power off and on never together; repair steps and photos alone). The first note of a case also lists the project's earlier cases (project name =
  `cases.site`, required; `db.project_key` makes spacing and capitals not matter) and the fault's experience. At close,
  `engine.on_close` records experience and saves a new tree version when the case found a new cause;
  `engine.on_feedback` adds the technician's real cause (matched to the tree by `ai.match_real_cause`).
- Two modes per case (Nahid, 26 Dec; `case_state.mode`): "diagnostic" = all of the above; "auto" = the most probable solution at once,
  then the next, questions only when really needed (`prompts.MODES`, the same system prompt for both; the state note names the mode).
  No fixed limit of questions: from the third card on the note only reminds the AI that the solution comes first (`engine.AUTO_CARDS`).
  `engine.AUTO_MAX` solutions that did not work -> diagnostic by itself (its tries start again: `engine.attempts`); by hand with
  `engine.set_mode`. Auto asks first about a step marked Problem / FAIL (`engine._went_wrong`); no stage escalate before
  Diagnostic's own tries are used. Opening questions are built and saved in auto, but shown only in diagnostic. After changes run
  `scripts/test_modes.py` (free); real AI: `scripts/run_tests.py --mode auto`.
- Problems without a fault code are saved like codes (`problem_name` -> concept id `p-<slug>`); the quick
  check (`ai.check_message`) also recognises a known problem. Knowledge tables: one `knowledge` table
  (kind physical / electrical / part / question), filled by solved cases (and manuals, Step 7); the AI
  searches them with the `search_knowledge` tool (also every controller's fault codes). `search_manual`
  scope "other" searches the other controllers' manuals (labelled "ideas only"); all searches widen the
  words with the manuals' name groups (`knowledge.expand_query`). `engine.unknown_codes`: every fault code a reply names
  must be in the manual's fault table (else one retry).
- Internet, the last resort: tool `search_internet`, unlocked by `engine.internet_allowed` (failed fix +
  70% of main causes ruled out, technician asks, or a general question; 2 uses per case); runs
  `ai.internet_research` (separate Haiku call, basic web search, approved sites only, max 3 searches). The list per module: `module.json` / `INTERNET_SITES`, changed
  by an admin on `/admin/sites` (`app/sites.py`). Never an open internet search (Nahid 25 Dec); empty list = no search.
- History (🕘 in the header, `/api/history`): every case, open or finished, with its whole chat; a
  finished case can be reopened (`/api/cases/{id}/reopen`) and continued.
- Unsolved: `engine.escalation` drafts the English manufacturer email from the case record (facts only,
  "[please fill in]" for gaps); the technician edits and sends it from their phone (mailto / share). Tap answers (Yes/No, number, Done/Problem, can't answer) go to the next ask
  without an AI call unless the condition says so. Reasoning is shown only on "কেন?". No separate
  safety line: the start screen carries the general safety warning; lockout is said inside an ask
  that touches wiring, and the hard safety rules (emergency, no bypass, no live work) still apply. Voice: the phone's Chrome speech
  recognition (bn-BD) for input, the phone's own Bangla voice for read-aloud; both free, no AI.
  iPhone has no Bangla speech recognition (Apple does not offer it), so the 🎤 is hidden there (`VOICE_OK`).
- Engineer first, manual for this machine's facts: when the manual does not cover a
  situation the AI still diagnoses, marking those steps (সাধারণ জ্ঞান) and causes as Hypothesis. It
  never invents machine-specific details (fault code meanings, parameters, terminals). It asks for
  photos (📷) when seeing would help.
- Topic check (`ai.check_topic`, `TOPIC_CHECK=1`): before each message a tiny Haiku call (no manual,
  thinking off, JSON answer) decides if it is about lift/electrical work. Off-topic (religion,
  politics, ...) gets the fixed Bangla `ai.OFF_TOPIC_REPLY`, nothing is stored and the diagnosis AI is
  not called. Errors let the message through. The diagnosis prompt's "Scope" section is the backup.
- The AI's look-up steps (tool calls and results) are stored as `hidden` messages and resent
  unchanged on later turns; the screen, summary and admin counts skip them.
- Top-level `cache_control` (5-minute TTL) caches the prefix, so look-up rounds are cheap.
- Assistant replies are stored exactly as returned (all content blocks) and sent back unchanged
  on the next turn. Do not edit or drop stored blocks: newer models check that history is unchanged.
- Thinking blocks are bound to the system prompt + tools they were made with. Every diagnosis
  request sends `thinking.block_binding.prefix_mismatch_behavior: "drop_block"` (beta
  `thinking-binding-controls-2026-08-01`), so improving `prompts.py` or `TOOLS` drops outdated
  thinking in open cases instead of a 400 "bound to a different conversation". Keep it.
- Haiku has no server-side refusal fallback; a refusal shows a "please rephrase" error.
  Sonnet 5.5 requests use the server-side refusal fallback (`fallbacks="default"`, beta
  `server-side-fallback-2026-07-01`). Always check `stop_reason` (`refusal`, `max_tokens`).
- Model rules to remember: no assistant prefill; do not send `temperature`/`top_p`/`budget_tokens`;
  `thinking: {type: "disabled"}` is rejected on Sonnet 5.5; forced `tool_choice` is rejected.
  When unsure about the API, use the `claude-api` skill before writing code.
- `MOCK_AI=1` answers with canned text and costs nothing. Use it to test screens.
- `PRACTICE=1`: the real AI with a separate practice database (`data/practice/`), shown on screen as
  অনুশীলন. Trying things out never sets a fault's saved tree in the real database.

## Language rules (product)
- **One language setting for the whole app** (Nahid, 22 Dec): Bangla (default) or English, never both in one
  text. Every text a person sees needs both: `t("বাংলা", "English")` in Python (`app/i18n.py`), `L(bn, en)` in
  `static/app.js`, `data-en` in `static/index.html`, `_en` twins in `modules/*/module.json`. An open case follows
  (`engine.set_language`); the app note tells the AI. Only the engineering review pages are English only.
- Technical terms, fault codes, terminal names, part names and units stay in **English, exactly as in
  the manual**. Numbers people type or say go through `i18n.number` (Bangla digits).
- Manuals are in English.

## Safety rules (never weaken these)
- Emergency first (trapped passengers, fire, smoke, shock, injury): stop diagnosis, call the
  emergency number (`EMERGENCY_NUMBER`, 999 in Bangladesh),
  official rescue procedure by trained people only.
- Never advise bypassing or jumpering any safety circuit or device.
- No live electrical work advice; lockout/tagout and verify zero voltage first.
- This machine's facts (fault code meanings, parameters, terminals, values) must be looked up in the manual,
  never invented; say clearly when the manual does not cover something. Page references are shown only
  when the technician asks (client's request). General engineering knowledge is allowed but always
  marked (সাধারণ জ্ঞান), never as Fact.
- Every conclusion labelled Fact / Technician report / Hypothesis (High/Moderate/Low) / Unknown.
Any change to `app/prompts.py` must keep all of these. The red emergency button in the app must
keep working without the AI.

## Run and test
```
pip install -r requirements.txt
python -m uvicorn app.main:app --reload        # then open http://localhost:8000
```
- On a phone on the same Wi-Fi: `python -m uvicorn app.main:app --host 0.0.0.0` and open
  `http://<computer-ip>:8000`.
- Client demo on phones: `START_DEMO.bat` / `python scripts/start_demo.py`: a PERMANENT link through
  Tailscale Funnel (`https://<TAILSCALE_NAME>.<account>.ts.net`; Windows: official installer, Linux: own copy
  in `tools/tailscale` run as the user, login kept in `data/tailscale`; sign in once in the browser, or
  `TAILSCALE_AUTHKEY` in .env joins without a browser; Funnel switched on once per account). Backup when
  Tailscale cannot be used or `DEMO_LINK=cloudflare`: Cloudflare Quick Tunnel (link changes every start).
  People log in with their own account (no shared code since 22 Dec). QR page in
  `data/demo_link.html`. The .bat installs Python if missing. Client package: `scripts/make_client_zip.py`
  (zip with a ready .env; contains the API key and optionally a Tailscale auth key).
- Accounts (`app/accounts.py`, Nahid 22 Dec): login by email or an optional username (never like an email, so it cannot stand for another address), phone optional. Create account → (`unverified`, link by
  email when `app/mailer.py` is set up) → status `new` → an admin
  approves on `/admin/users`; roles `user` and `admin` only (more when they have a screen). Session cookie,
  30 days. New routes need `Depends(current_user)`, case routes `Depends(own_case)` (technicians open only
  their own cases, admins all), admin pages `Depends(check_admin)`. Without email settings the admin gives a
  temporary password. Google / Microsoft / Facebook: `app/social.py`, setup in `docs/LOGIN_SETUP.md`; only Google's
  email counts as checked. In the Android app these logins must open in the phone's browser (Google blocks WebViews). First admin: `data/first_admin_password.txt`; `scripts/reset_admin.py` repairs it.
  After any change to routes or accounts run `scripts/test_accounts.py` (free, throw-away database).
  The export never contains accounts; a merged case goes to the account with the same email, else to nobody (admins only).
  With email set up nobody can be approved before their address is confirmed (`accounts.unproved`, Nahid 25 Dec).
- Client updates (`scripts/old_version.py`, Nahid 22 Dec): while a version has no data, the start asks for the older
  folder and copies its data. Client packages keep data in `~/MAD AI data` (`DATA_DIR` in the zip's `.env`), here it stays
  `data/`. So: never write program data below `ROOT / "data"` in the app, use `config.DATA_DIR`; database changes must
  upgrade old databases in `db.init()`. While MAD AI runs, the blue start page has a button to add another folder's
  cases (`merge_page`, this computer only). After changes run `scripts/test_update.py` (free).
  "Copy MAD AI" on the same page (`scripts/portable.py`, Nahid 28 Dec): program + data in one new folder for another disk or computer,
  with `DATA_DIR=data` (a relative DATA_DIR counts from the program folder). Never copy `data/tailscale` or `data/android` with it.
- Android app (`android/`, Nahid 22 Dec): a thin Java window around `static/`; build with `scripts/build_apk.py`
  (tools in `~/Android`, see `android/README.md`). `static/android.js` gives `app.js` the browser features a WebView lacks
  (SpeechRecognition, speechSynthesis, share, second window) through `window.MadAiApp`; use that name to test
  "are we in the app". Signing key in `data/android/`: never commit, never replace (phones would refuse updates).
  Email links open the app: https links of the built-in address (verified through `static/assetlinks.json`, written by the
  build) and `madai://open?link=...` from the browser page `viewInApp`; `MainActivity.openLink` takes only links of its own server.
  New screens: check that the back button closes them (`madaiBack` in `static/android.js`).
- Admin pages (users, cases, feedback, reviews): log in as an admin, ⋮ → Admin.
- Client test data: their "Export data" zip is merged here with admin → "Import data" or
  `scripts/import_data.py <zip>` (`app/merge.py`; backup first, trees added as new versions).
- Feedback only at the end of a case (Nahid, 2026-12-13: no 👍/👎 under answers): solved yes / partly /
  no, the real cause and comments, both with 🎤. The admin page and the QR page have "Export data"
  (`/admin/export.zip`): database copy, cases CSV, and the not (fully) solved cases as
  `new_test_cases.json` (real cause as the expected answer). Add those to `tests/cases.json` and use
  them to improve `app/prompts.py`.
- `scripts/run_tests.py` runs cases through the engine in a throw-away database; `--repeat 5` runs a
  case 5 times and reports whether the first questions were the same (consistency).
- After a change, run in `MOCK_AI=1` mode and click through: pick equipment, send "E42", tap answers
  through the questions, send a message with a photo, finish case, submit feedback, open the admin pages.

## No assistant name in this project (Nahid, 2026-12-13)
- Never write the assistant's or the AI provider's product name in commit messages, file contents,
  comments or docs; write "the AI", "the AI coding assistant" or "the Anthropic API" instead. Never
  add a Co-Authored-By line (or any other attribution line) to commits.
- Only technical names that must stay exactly as they are: the model IDs the API needs (for example
  in `DIAGNOSIS_MODEL`), this file's name, the install link and command in START_HERE.md, the API
  reference skill's name, and the hosted test-case form's platform code (`docs/testcase-collector/`).

## Change log (Nahid, 2026-12-13: always, in detail)
- `CHANGELOG.md` lists every change, newest first. Every commit that changes behaviour adds its entry
  under **Unreleased** in the same commit: what changed, which behaviour was added or removed, the
  files, and why (Nahid's request, a test result, a bug). Detailed enough that Nahid can later ask
  "what changed in X?" and it can be answered from this file.
- Version (Nahid, 28 Dec): the file `VERSION` (1.0 Beta 1, 1.0 Beta 2, ... then 1.0; later 1.1 Beta 1 = new features, 2.0 Beta 1 = big change) is the
  only place; everything reads it. File names and git tags: `1.0-beta.1` (without "v": the tag `v1.0` is the first prototype). Nahid gives the number. After a change to the app ask which version it becomes, suggest one, never choose it alone.
  Then: `VERSION`, its list of major changes for admins in `app/whats_new.py` (Bangla + English), **Unreleased** in the change log becomes "Version <number>" with date and zip name, and the commit gets the tag
  (`git tag 1.0-beta.2 && git push origin 1.0-beta.2`). `scripts/make_client_zip.py` refuses one version for two different packages.
- Versions so far: v1.0 first prototype (11 Dec), v2.0 investigate-first instructions (11 Dec),
  v3.0 the owner's workflow system (13 Dec), v5.0 accounts, Android app, new flow, manual upload (25 Dec; 4.x had no tag), then 1.0 Beta 1 (28 Dec, newer than 5.0) Auto mode. `git diff v2.0 v3.0` shows every changed line.

## Conventions
- Small, readable code with short comments explaining *why*. No clever abstractions.
- Keep the AI's instructions free of dates, ids or anything that changes per request (it breaks caching).
- Never commit `.env`, `data/`, or real manuals that you are not allowed to share.
