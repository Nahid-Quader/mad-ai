# MAD AI change log

Every change to the app, newest first, in detail: what changed and which behaviour was added or
removed, so any version can be checked later. Each version also has a git tag (`v1.0`, `v2.0`,
`v3.0`): `git diff v2.0 v3.0` shows every line that changed between two versions.

How this file is kept (rule in `CLAUDE.md`):
- Every commit that changes behaviour adds its entry under **Unreleased** at the top, in the
  same commit: what changed, the new or removed behaviour, the files, and why (a request, a test
  result, a bug).
- Since 28 December 2026 the numbers start again on the way to the official 1.0: 1.0 Beta 1, 1.0 Beta 2, ... 1.0, then 1.1 Beta 1
  (new features) or 2.0 Beta 1 (big change). Nahid gives the number; it stands in the file `VERSION`. **Unreleased** then becomes that version, with its date, zip name and git tag.

Note on names: "version 2" in `docs/PLAN_V2.md` means the client's second requirements document
("MAD AI add 1"). That document is built in **app version 3.0** below.

---

## Unreleased

## Version 1.0 Beta 1 (28 December 2026): Auto mode, version numbers
Client zip: `mad-ai-client_1.0-beta.1.zip`, app: `mad-ai-client_1.0-beta.1.apk`. Everything since version 5.0, and
newer than 5.0: the counting starts again, versions 1 to 5 were the prototypes before the first beta.

### New: "What's new" window for admins, and a notice about copying (Nahid, 28 Dec)
Why: the client should notice the new functions, and that copying the program folder by hand leaves the data behind.
- App: after every login an admin sees a window with the major changes of this version, with the notice about copying on top.
  Who is still logged in sees it once after an update. ⋮ → "What's new" opens it again. Users do not see it.
- The lists are in `app/whats_new.py`, one per version, in Bangla and English. `make_client_zip.py` says so when a version has none.
- Blue start page: a window explains the "Copy MAD AI" button, once per version (not at the very first start, when there is
  nothing to copy yet).
- Files: new `app/whats_new.py`, `app/main.py` (`/api/whats-new`), `static/`, `scripts/start_demo.py`, `scripts/make_client_zip.py`,
  `scripts/test_accounts.py`.

### New: copy MAD AI with all its data to a disk or another computer (Nahid, 28 Dec)
Why: the data lies in "MAD AI data" outside the program folder, so copying only the program folder to another computer lost it.
- The blue start page has a button "Copy MAD AI" (this computer only). The person chooses a USB disk or folder; a new folder
  `MAD AI <version> <date>` is made there: program, settings, all cases, photos, accounts and uploaded manuals. MAD AI can keep
  running; nothing here changes. A progress page, a check for free space, and a copy that fails leaves nothing behind.
- The copy keeps its data inside its own folder (`DATA_DIR=data`, now counted from the program folder), on any disk or computer.
- Not copied: this computer's link and Tailscale login (so the other computer gets its own link), `.venv` and `tools` (made
  again there), old database backups, practice cases, the Android signing key.
- A folder copied by hand together with `.venv` starts too: a `.venv` from another computer is noticed and made again
  (`START_DEMO.bat`, `start_demo._works`). Not yet tried on a real Windows laptop.
- First start without data: the page also looks on other disks, explains how to bring the data from another computer, and
  accepts a folder that has accounts but no cases yet. A "MAD AI data" folder in its place is still used without a question.
- Files: new `scripts/portable.py`, `scripts/old_version.py`, `scripts/start_demo.py`, `START_DEMO.bat`, `app/config.py`, client guide,
  checks in `scripts/test_update.py`.

### New: one version number everywhere (Nahid, 28 Dec)
Why: the zip was always called `mad-ai-client.zip`, and nobody could see in the app which version was running.
- The file `VERSION` holds the version. It is shown in the ⋮ menu, on the login page, under every admin page, on the blue start
  page, in the black window, in the client's guide and on the address page of the Android app.
- `scripts/make_client_zip.py` writes `mad-ai-client_<version>.zip`. When a zip of that version exists and something changed since,
  it asks for a new version (it suggests the next beta and the official one) and puts it into `VERSION`; it can also be given:
  `make_client_zip.py "1.0 Beta 2"`. File names have the usual short form, `1.0-beta.2`. When nothing changed, the same version is made again. A stopped run leaves no half zip.
- Tried: the real 5.0 client package was used (accounts, logins, a lift and a generator case), then this version was started on the
  same data: everything was there, nobody had to log in again, the old cases went on, and a backup of the database was made.
- `scripts/build_apk.py` with an address or "ask" writes `mad-ai-client_<version>.apk`; without, `mad-ai.apk` for the own computer
  as before. The app's version name is the same number instead of the date.
- Files: `VERSION`, both scripts, `scripts/start_demo.py`, `app/config.py`, `app/main.py`, `app/admin_ui.py`, `static/`,
  `docs/client-guide/index.html` (`{VERSION}` is filled in), `start.html` of the Android app, checks in `scripts/test_update.py`.

### New: Auto mode beside the step-by-step mode, now called Diagnostic (Nahid, 26 Dec)
Why: a technician often wants the most likely fix at once instead of answering the tree's questions first.
- **Auto**: MAD AI uses everything it has (message, photos, situation, machine record, earlier cases, experience, fault
  list, problem tree, manual) and gives the most probable solution at once, on the same solution card ("Likely solution 1").
  "Not Solved" gives the next one, for another cause. It asks only what it really needs, with no fixed limit
  (Nahid, 26 Dec; at first at most two question cards). Solution first: after two question cards without one the app reminds the AI
  to give it, unless one more answer would really change it (`engine.AUTO_CARDS`). Its question is no longer sent back. Why: in
  the guide shoe test the runs that asked more at the start needed fewer solutions. Not yet tried with the real AI.
- **After 3 likely solutions that did not work** (`engine.AUTO_MAX`) the case goes on in Diagnostic mode by itself, says so in
  the chat, and keeps all answers and results. Diagnostic then has its own 3 tries before the manufacturer's report.
- **Diagnostic**: the way it was. Its instructions got one more part that explains the two modes (`prompts.MODES`).
- Start screen: a choice Auto / Diagnostic with an information button; Auto is chosen at first, the phone remembers the last
  choice. In the chat a button beside "Home" shows the mode (only its icon, ⚡ or 🔍: Nahid, 26 Dec) and changes it at any time: MAD AI answers again in the new mode
  at once (one AI answer), with the answers given so far. After an AI error the case is as it was.
- Unchanged in Auto: the lockout step, the test after the repair, emergencies, never bypassing a safety device, facts only from
  the manual. New for Auto: never guess by resetting a protection that tripped, or by adjusting a brake or safety device.
- The app marks the cause of a likely solution that did not work as "less likely", unless one of its steps could not be done.
- Learning (both modes): only the steps of the solution that worked are kept as the fix, not those of the earlier tries. A new
  tree is never saved with the steps of a solution as its opening questions.
- Database: `case_state.mode`; cases from before are Diagnostic. The AI's reply format is unchanged.
- Files: `app/engine.py` (`start_mode`, `set_mode`, `attempts`, `auto_cards`, `handle_result`), `app/prompts.py`, `app/main.py`
  (`/api/cases/{id}/mode`), `app/db.py`, `app/ai.py` (test answers), `static/`, `scripts/run_tests.py --mode auto`, new
  `scripts/test_modes.py` (free).
- **Tried with the real AI** (Nahid, 26 Dec; 18 made-up cases, then the doubtful ones again, about $0.51 in all; a second AI played
  the technician, so its "solved" was checked by reading the cards). Worked: first message to solution card, "Not Solved" to
  another cause, Diagnostic after 3, changing by hand, a jumper refused, trapped person and fire first, a vague message asked about.
  Right fix found in 8 of 12 solvable cases in the first run (7 with solution 1, one with solution 2), a ninth (oil leak) partly and
  fully in the second run. Not found: door vane clearance at one floor, a broken door guide shoe (it said to check the door and
  report damage), moisture in the motor cable (it changed the input filter). Not the same every time:
  the stone in the door track was found in the first run, but in the second the first solution cleaned the lock contact instead. First answers mostly took 40-60 s.
- **Second test with a better technician** (Nahid, 26 Dec: the AI coding assistant answers as the technician, only MAD AI's own answers
  use the API; 5 cases, one of them run twice, $0.13). Solved: stone in the door track (solution 1), damp motor cable (solution 2).
  Not found: door vane clearance and broken guide shoe (3 wrong solutions, then Diagnostic by itself), air in the generator's fuel
  line. Open point: when a step is marked "Problem" or a check finds something, the AI goes to another cause instead of asking what
  was seen (the bubbles that did not stop, the door that sticks by hand).
- **The three cases Auto did not find, continued in Diagnostic** (same day, same way, $0.09): the generator's air leak solved with
  Diagnostic's first solution (loose joint between tank and filter), the broken guide shoe with its second (the first one asked
  whether the shoe is broken, but did not say to replace it). Not found: the door vane clearance on floor 7; the vane was never
  asked about, and the AI went to the manufacturer's report without a solution of its own in Diagnostic, counting Auto's 3 tries.
- **Two changes after these tests** (Nahid, 26 Dec):
  - Auto follows a clue: when a step of the failed solution is marked "Problem" or FAIL, MAD AI first asks one short question about
    what was seen there; it does not count as a try. The app sends a solution without that question back once (`engine._went_wrong`,
    `prompts.MODES`). For another abnormal finding the AI is told to ask too, but the app does not check it.
  - Diagnostic always has its own 3 solutions: the AI is told that Auto's do not count and to look for new causes when the list is
    empty. Giving up earlier is sent back once (`engine._ai_turn`); it may still end when the technician asks for the report or only
    unsafe or specialist work is left. The technician can still ask for the report at any time.
- **The same 3 cases again from the start** ($0.13; stopped at the cost limit): generator's air leak solved in Auto with solution 2 (it
  asked about the bubbles). Floor 7 (door vane): Diagnostic no longer gives up and gave its own first solution, but a wrong one; not
  found. Broken guide shoe: not found this time (it was in the run before): after Auto's 3 tries it took the hall door as ruled out
  and searched the door motor; still open when the test stopped.
- **Two rules added to the AI's instructions after that** (Nahid, 26 Dec; both modes). Why: in the last run the AI took the whole hall
  door as "almost ruled out" after solutions that never touched the broken part, and never asked which door sticks by hand.
  - A failed solution rules out only the parts its steps really checked or repaired, not the whole door or system; when the facts
    still point there, its other parts are checked first. Lift and generator (`app/prompts.py`, `modules/generator/prompt.md`).
  - Lift only: when something sticks, first find which part does, by hand and locked out, before the motor and the wiring.
  - Tried with the real AI (same day, same way as above, $0.11): the broken guide shoe case 3 times from the start, found 3 of 3 times.
    Twice in Auto with solution 2 (it asked which door sticks, then where), once in Diagnostic with its first solution after Auto's 3
    tries. Before the rules Auto had not found it. Only this case was run again, not the floor 7 case or a generator case.
- Fixed after these tests (both modes):
  - Diagnostic could leave the technician without a question: when the AI gave no new ask because it counted on one it had planned
    before, the app dropped the planned one. It is now shown next (`engine._waiting`, `final_asks`).
  - An answer that was cut off (too long) gave an error; it is now made once more with less thinking (`ai.diagnose`).
  - The app put its lockout step before "bring the car to floor 7", which needs the power. When the AI's own lockout comes right
    after that step, it now stays there (`engine._MOVE_CAR`). The AI is also told to give moving the car as its own step before
    the lockout (`prompts.py`); in the second test all 5 cards that move the car had it right.
  - "বদলায়" (changes) was read as "replace" and brought a lockout step into simple checks (`engine._HANDS_ON`).
  - An emergency answer is never sent back for a missing form field: the fire case took 8 s instead of 32 s (`engine.rule_problems`).
  - "Lock out, disconnect the cable, measure" while still finding the cause was shown as a solution, with a test run while the cable
    was off, and counted as one of the 3 tries. A card that ends with a measurement is now a check (`engine._apply`).
  - "Lock ও tag লাগান" is known as a lockout step, so the app adds no second one (`engine._only_lockout`).
  - Changing from Auto to Diagnostic could bring the same solution again; the AI is now asked for checks (`engine.set_mode`).

## Version 5.0 (25 December 2026): accounts, Android app, new troubleshooting flow, manual upload
Client zip: `mad-ai-client_V5.zip`, app: `mad-ai-client_V5.apk`. Tag `v5.0`. Everything since version 4.1 (16 December; it had no
heading of its own, so its entries are below too). The client guide has a new part on installing the app.

### New: an admin uploads a manual in the app (Nahid, 25 Dec)
Why: a new manual needed four commands on the developer's computer.
- ⋮ → Admin → Manuals → Add a manual, for elevator or generator: PDF, Word (.docx) or photos, up to 100 MB. Kinds: a new
  machine's manual, or an extra document for a machine that is already there, or general.
- MAD AI reads the text and page pictures, recognises the machine, finds the fault table and copies the codes with causes,
  solutions, parts and checks. The page shows the progress and the cost; leaving the page or a restart does not lose it.
- **Nothing is used before an admin presses "Use this manual".** Codes that could not be copied cleanly wait apart; the
  admin corrects them beside the page picture or removes them. A manual in use can be switched off, or deleted.
- Scans are read by the AI from the pictures; more than 20 scanned pages asks first, with the expected cost. A locked,
  broken or empty file is explained in plain words. A manual without a fault table can still be used for searching.
- Copying a fault table is more exact: printed table lines are given to the AI, a code that runs over several pages is put
  together again, every code is compared with the page text, and only doubtful parts are read again by `CHECK_MODEL` (new in `.env`).
- The two scripts for manuals in `manuals/` use the same code. The generator lists already made are unchanged.
- "Add another folder's cases" also brings the uploaded manuals; manual rows without their manual are left out.
- Uploads are kept in `DATA_DIR/manuals/`, so a client's update keeps them. New packages: pypdfium2, pillow.
- Files: new `app/documents.py`, `app/extraction.py`, `app/uploads.py`, `app/manual_admin.py`, `scripts/test_manuals.py`;
  `app/manuals.py`, `app/knowledge.py`, `app/engine.py`, `app/main.py`, `app/merge.py`, `app/admin_ui.py`, `app/config.py`,
  `static/admin.*`, `scripts/extract_*.py`, `requirements.txt`.

### Changed: a clear sign while MAD AI is thinking (Nahid, 25 Dec)
Why: after sending the answers the chat looked switched off, with only a small grey text.
- A blue box with moving dots, scrolled into view; after 15 seconds it says that the work still goes on.
- The sent card stays readable and its button says "✓ Answers sent". "Main menu" is now called "Home" everywhere.
- Files: `static/index.html`, `static/app.js`, `static/style.css`.

### New: leave an open case and start another one (Nahid, 25 Dec)
Why: the only way out of a case was to finish it.
- "← Home" (হোম) beside "Finish the case" (and the phone's back button in the Android app) goes to the start screen. The case
  stays open; it is continued from 🕘 Earlier cases, with the text and answers that were not sent yet.
- The name "MAD AI" at the top left goes to the same start screen, from every screen.
- Not possible while MAD AI is answering or a photo waits to be sent: a late answer could land in the next case. The same
  check now protects "Continue this case" in the history.
- Files: `static/index.html`, `static/app.js`, `static/android.js`, `static/style.css`.

### Changed: "Add" without a Product Number says that it is optional (Nahid, 25 Dec)
- The old message "Enter the Product Number" made the optional field look required. File: `static/app.js`.

### Fixed: wrong causes in the Smile3000 fault list (25 Dec)
Why: comparing the new reading with the stored list and the manual's pages showed mistakes in ten codes.
- Causes that stood under a neighbouring code are at the right one: E01, E02, E05, E06, E12, E13, E33, E34. E29's solution and
  E35 (subcode 16), which were incomplete, are whole. The other 45 codes are unchanged.
- At start-up, a manual's rows that its corrected list no longer has are removed from the knowledge tables; rows learned
  from cases always stay. Before, the wrong rows would have stayed in every existing database.
- Starter tree for overcurrent: "input voltage too high" is marked as general knowledge, not as from this manual.
- Files: `app/db.py`, `app/knowledge.py`, `modules/lift/trees/`; the lists in `manuals/smile3000/` (not in git, they come
  with the client package).

### New: the approved websites are an admin page (Nahid, 25 Dec)
Why: the list for the internet search could only be changed in files.
- ⋮ → Admin → Websites shows the list of elevator and of generator; an admin adds or removes sites. The change counts at once.
- Still no open internet search: only these sites, and with an empty list no search at all.
- A site that does not exist, or that is closed to the AI's search, is explained when it is added. A site that closes itself
  later no longer makes the whole search fail; it is left out.
- Files: new `app/sites.py`; `app/ai.py`, `app/engine.py`, `app/db.py` (table `internet_sites`), `app/admin_ui.py`.

### New: the elevator's situation before the chat (client's "New function Elevator" document, 25 Dec)
Why: a new installation, a first problem and a problem caused by the last repair need different first checks.
- After the project, an elevator case first asks: New installation / Running elevator: new problem / Go to chat. A new
  problem is a first-time issue (error code, or "Don't know") or one that appeared while solving another error: then the
  earlier errors (up to 5) with the parameter changes that solved them, and the current error and subcode.
- The case is made only when this screen is left for the chat; "Main menu" leaves nothing behind.
- The AI gets the situation and the earlier changes with its first note and treats those changes as first suspects.
  They are also at the top of the chat and history, in the report, the summary and the manufacturer email.
- Only modules with "start_situation" in `module.json` (the elevator). New column `cases.situation` (older databases are
  upgraded).
- In an English case, Bangla words the AI sometimes leaves in its answer are translated before they are shown.
- Files: new `app/situation.py`; `app/main.py`, `app/db.py`, `app/engine.py`, `app/ai.py`, `app/modules.py`,
  `modules/lift/module.json`, `static/`, `scripts/test_accounts.py`.

### New: the solution card and its three buttons (client's "New function" documents, 25 Dec)
Why: the repair came one step at a time, and what came of it was asked only in the form at the end.
- When the cause is found, the whole fix is on one card: every step with "how to do it", and the test after the repair.
  Steps are marked Done / Problem; the marks survive a reload.
- The lockout is a step of its own. The steps after it stay locked until it is marked done. The app adds it when the AI
  left it out before work on a part, and adds a test when there is none, whatever the AI says.
- Problem Solved: the case is saved and closed at once, without a question. Then a page with 1 to 5 stars and an optional
  box for the real cause, then History. The summary is written in the background.
- Not Solved: the AI looks again. After the third time no new solution, but the report for the manufacturer
  (email and full report buttons).
- New Error: asks for the new code; the chat and all values stay, the diagnosis and the three tries start again.
- Finishing form of the generator: first solved yes / no; the other statuses only when it is not solved.
- Star rating in the admin's case list, the CSV and the report. New column `feedback.rating` (older databases are upgraded).
- Repair steps of an older open case still work one at a time until the AI's next solution.
- Files: `app/engine.py` (`_as_solution`, `handle_result`), `app/main.py` (`/result`), `app/ai.py` (answer type `verify`),
  `app/db.py`, `app/report.py`, `app/prompts.py`, `modules/generator/prompt.md`, `static/`, `scripts/test_accounts.py`;
  new workflow versions `rules.v4`, `error_code.v4`, `physical.v3`, `electrical.v3`, generator `rules.v3`, `error_code.v2`.

### New: several questions on one card (client's "New function" documents, decisions of Nahid, 25 Dec)
Why: answering one question at a time is tiring when several facts are needed to find the cause.
- The AI puts 2 to 5 questions that belong together on one card, the most probable first. Each answered question turns
  green with a ✓, a counter shows how many are left, one button sends all. Unsent answers survive a reload.
- A question alone is still possible, and repair steps and photos are always alone. Checks with the power off and checks
  with the power on or the lift moving never share a card; the app enforces this, whatever the AI says.
- New answer type "choice" (2 to 4 options to tap). New "possible causes" list above the questions. New "how to check"
  window with short steps.
- The ready-made questions of common faults were written before this: the app groups facts and readings, and
  power-off checks, by itself.
- The question format is described once in the AI's reply format (`$defs`): written twice, the AI service refused every
  request. Only a real AI run shows this, not MOCK_AI.
- Files: `app/engine.py` (`card`, `handle_answer`), `app/ai.py`, `app/prompts.py`, `app/db.py`, `app/main.py`,
  `modules/generator/prompt.md`, `static/app.js`, `static/style.css`, `static/index.html`, `scripts/run_tests.py`; new
  workflow versions `rules.v3`, `error_code.v3`, `physical.v2`, `electrical.v2`, generator `rules.v2`.

### New: add the data of another MAD AI folder (Nahid, 25 Dec)
- The blue start page has a button "Add data from another MAD AI folder". On this computer only, it asks for the folder
  and adds its cases and chats, problem trees, knowledge and generator records. Nothing is deleted, a backup is made
  first, the other folder is not changed, and a second time adds nothing twice.
- A case goes to the account with the same email address, otherwise only admins see it. Accounts are not added.
- A version that has no data yet still copies everything, accounts included, as before.
- The merge also reads a database that is open or was not closed properly.
- Files: `scripts/old_version.py`, `scripts/start_demo.py`, `app/merge.py`, `scripts/test_update.py`.

### Changed: no approval before the email address is confirmed (Nahid, 25 Dec)
Why: an admin could approve an account made with a wrong or somebody else's address.
- While email is set up, such an account has no Approve button and the server refuses it. The admin can send the link
  again or reject. The admins get an email once the person has confirmed (also when they confirm with Google).
- Files: `app/accounts.py` (`unproved`), `app/social.py`, `scripts/test_accounts.py`.

### Removed: "Engineering review" from the admin menu (Nahid, 25 Dec)
- The seven engineering pages are no longer in the menu or on the overview. They still open by their address (for example
  `/admin/components`), and what they stored and approved still counts. File: `app/admin_ui.py`.

### Changed: professional admin pages (Nahid, 22 Dec)
Why: the pages looked like raw HTML and everything was one long list of links.
- One frame for all admin pages: a menu in sections (Manage, Settings), on a phone a top bar with a
  back arrow and tabs at the bottom, on a computer a menu at the left. New start page `/admin` (who waits, cases, solved).
- Cases have their own page `/admin/cases` (search, filter, one user's cases, 50 at a time); export and import moved to
  `/admin/data`. Users: search, filters, cards, seldom used actions behind "⋯", "Add user" on its own page, the
  temporary password with copy and send buttons.
- Wide tables become cards on a phone. "Are you sure?" and "done" messages are the app's own, not the browser's.
- The phone's back button closes a menu or dialog, else goes one level up: page → overview → app.
- Files: `app/admin_ui.py`, `static/admin.css`, `static/admin.js` (new), `app/main.py`, `app/accounts.py`, `app/email_setup.py`.

### New: login with a username (Nahid, 22 Dec)
- Optional, chosen when creating the account, in the profile, or by the admin. Login and "forgot password" take the email
  or the username. The first admin keeps "admin" as username. Wrong tries count together for both names.
- The account number is no longer shown in the profile.
- Files: `app/accounts.py`, `app/db.py` (column `users.username`), `static/index.html`, `static/app.js`.

### Changed: links in emails open the Android app (Nahid, 22 Dec)
- The confirmation, new password and admin links open the app. Android allows this by itself when the app is installed while MAD AI
  is running (it checks `/.well-known/assetlinks.json`). Otherwise the browser asks: "Open in the MAD AI app" or "Continue
  in the browser"; the link is used up only after that choice. The app accepts only links of its own MAD AI address.
- Emails have a real button; the plain text with the link is still inside for simple mail programs.
- Needs the new APK. Files: `android/` (manifest, `MainActivity.java`), `scripts/build_apk.py`, `static/app.js`, `app/mailer.py`, `app/main.py`.

### Changed: errors in forms are red (Nahid, 22 Dec)
- A wrong password (and every other problem in a login or account form) stays in red above the button until the person
  types again; the password box gets a red border. Before: a small grey message at the bottom for a moment.
  Files: `static/app.js` (`onForm`), `static/style.css`.

### New: updating keeps the client's data (Nahid, 22 Dec)
Why: a new zip is unzipped into a new folder, so the new version started empty while all cases were still in the
older folder; deleting that folder would have lost them.
- **First start of a new version without data:** a page in the browser, and bold text in the black window, say not to
  delete the older folder. The page lists the older versions found on the computer (with their number of cases) or
  lets the person choose the folder; the data is then copied: cases, photos, records, accounts, email settings.
  The older folder is never changed; a copy that is not complete is refused.
- **The data now lives outside the program folder** in the client's package: `MAD AI data` in the user's own folder
  (`DATA_DIR` in its `.env`). Later versions find it without asking. This computer's `data/` stays where it is.
- Before a new version opens the data, a backup goes to its `backups/` folder (the last 3 are kept).
- The page with the QR code repeats the warning until the admin has logged in; the client's guide has a warning at the
  top and an "update" chapter.
- Fixed: the desktop shortcut was made only once, so after an update it would have started the older version.
- Files: `scripts/old_version.py`, `scripts/test_update.py` (new), `scripts/start_demo.py`, `scripts/make_client_zip.py`,
  `app/config.py`, `docs/client-guide/index.html`. Tested on Linux with a real V4.1 folder; not yet on Windows.

### Changed: the generator's Product Number is optional (Nahid, 22 Dec)
- A generator case starts with only the project name. Without the number there is no record, no maintenance list and no
  history of that one machine; the AI is told so, asks for make or model only when needed and never for the number.
- A second tap on a chosen generator takes the choice back; a number typed but not added is used too.
- Files: `modules/generator/module.json`, `static/app.js`, `app/engine.py`.

### New: Android app (Nahid, 22 Dec)
Why: the client's employees should install MAD AI from a file, not use a browser, and speech to text should
work better.
- **`mad-ai.apk`** (Android 8 and newer, own icon), built with `scripts/build_apk.py`; the project is in `android/`.
  The screens still come from the server, so most changes need no new APK.
- 🎤 uses the phone's own speech to text, Google's service first (it knows Bangla; the standard one on some phones may not).
  🔊 read aloud, camera and gallery, share, the report with print / PDF, and downloads also go through the phone.
- The address of the MAD AI computer is inside the APK and can be changed: ⋮ → "MAD AI address" (app only).
- "No connection" page inside the app: try again, change the address, and the emergency steps of the machine type
  chosen last with the call button; works without internet.
- Back button: closes what is open, goes back a screen, else leaves the app without logging out.
- Google / Microsoft / Facebook buttons are hidden in the app for now (Google refuses logins inside an app).
- A lost connection now gives a message in the app language instead of the browser's "Failed to fetch".
- Phones now ask each time whether the screens changed (`Cache-Control: no-cache`), so no old version stays.
- Files: `android/`, `static/android.js` (does nothing in a browser), `static/app.js`, `static/index.html`, `app/main.py`,
  `scripts/build_apk.py`; `scripts/make_client_zip.py` leaves the Android project out of the client's zip.
- Tested on a virtual phone (Android 16) with practice answers. Not yet on a real phone.

### New: one language for the whole app (Nahid, 22 Dec)
Why: every label was "Bangla (English)", and the answer language was a second, separate setting.
- **One setting**, Bangla (default) or English, a small list on the login screen and in the ⋮ menu: every screen, message,
  safety and emergency text, the microphone, the AI's answers, the case summary, the report, emails and
  the user / cases / log pages. The doubled "Bangla (English)" labels are gone.
- Changing it inside a case translates the question on the screen and the ones after it; a half-typed
  message is kept. Older messages stay in the language they were written in. The AI follows the setting
  also when the technician writes in the other language (before: it answered in the technician's).
- Stay English: manuals, fault codes, part names, problem trees, the email to the manufacturer and the
  engineering review pages.
- Files: `app/i18n.py` (new: `t()`, cookie `madai_lang`), all of `static/`, `app/report.py`, `app/modules.py` and
  `modules/*/` (texts with `_en` twins), `app/prompts.py` and `modules/generator/prompt.md` ("app language"
  rule instead of "Bangla by default"), `engine.set_language`. Removed: the language link in the chat.

### Fixed: Bangla digits in the number box of a question (Nahid, 22 Dec)
- The box for a reading (voltage, ...) refused Bangla digits, typed or spoken: browsers allow only 0-9 in a
  number box. It is now a normal text box with its own 🎤, and reads "২৩০", "২৩০ ভোল্ট", "12,5" and "1,500"
  (before: "1,500" became 1.5). Also for the running hours of a service (`i18n.number`).
- The answer buttons of a new question could end up behind the message box; they now stop above it.

### New: personal accounts and login instead of the shared codes (Nahid, 22 Dec)
Why: the client's employees will try the app; the shared access code changed on every start (an
installed app would ask for it each time), and nobody could see who worked on a case.
- **Create account / login** with the email address (`app/accounts.py`, `static/`): name, email, password,
  country, optional phone number. A new account waits until an admin approves it. A phone stays logged
  in for 30 days after its last use. Guessing passwords is slowed down.
- **Emails** (`app/mailer.py`, optional, free with a Gmail account): a link to confirm the address of a new
  account, a link for a forgotten password, a note to admins when somebody waits and to users when they
  are approved. Set up by the admin in the app (`/admin/email`, `app/email_setup.py`): address and app password;
  saved only when a test email worked, on this computer only, never in the export. Not set up: the admin sees "email not checked" and gives temporary passwords by hand.
- **Continue with Google / Microsoft / Facebook** (`app/social.py`, optional): name and email come from there.
  A button shows only when its keys are in `.env`. The admin still approves. Steps: `docs/LOGIN_SETUP.md`.
  They show as a row of the companies' logos under "or continue with".
- **Red number** on ⋮ and its Admin line (admins only): how many people wait for approval or a new password.
- **Change password** logs the person's other phones out. **Profile**: change name and phone.
- **Header**: the red emergency button is an icon without a word (its name stays for screen readers).
- **⋮ menu**: profile, earlier cases, language, change password, Admin (admins), logout. The red
  emergency button also works before login.
- **Own cases only**: technicians see and open only their own cases; admins all, with names. The AI still
  uses a project's earlier cases from everyone. Cases made before accounts are seen by admins only.
- **Name on every case and service**: from the account; the optional name box is gone.
- **Admin**: `/admin/users` (approve, reject, add, reset password, switch off / on, make admin),
  `/admin/log` (who did what), cases per user. All admin pages now need an admin login.
- **First admin**: `admin` with a random password made at the first start, shown on the start page; at the
  first login they give their own email and password. `scripts/reset_admin.py` when forgotten.
- **Removed**: `ACCESS_CODE`, `ADMIN_CODE` and `?code=` in addresses (old lines in `.env` are ignored).
- **Export / import**: the export holds no accounts, passwords or action log; imported cases belong to
  nobody, a case that was here already keeps its owner (`app/merge.py`).
- **Start screen**: the equipment step is hidden while a type has only one machine; a small line still
  names it (Smile3000).
- Tables `users`, `identities`, `email_links`, `sessions`, `audit_log`, column `cases.user_id` (added to existing
  databases by itself). `scripts/start_demo.py` keeps the phone link in `data/public_url.txt` for the emails.
- New free test: `scripts/test_accounts.py`. Client guide, README and settings example updated.

### Changed: first start on Windows says "no need to log in to Tailscale" (Nahid, 16 Dec)
- After Tailscale's installer, Tailscale's own app opens and asks to log in. With the auth key in
  the client package nobody has to (tested on Windows 16 Dec). `scripts/start_demo.py`
  (`ts_install_windows`) now says so in English and Bangla: close that window, then type Y and
  press Enter; the script waits for that before it joins the account itself. Without an auth key it
  says the sign-in page opens next. The client guide (`docs/client-guide/index.html`) step says the
  same.

### Fixed: four generator bugs found in the final scan (Nahid, 16 Dec: "final scan on any bug")
Each one was reproduced in a throw-away database first, then fixed and tested again (whole
generator case in test mode through the server, plus one real AI case).
- **Product Number with "/"** (for example `HEMS/G/01`): the record form and the 🔧 maintenance
  window answered "not found", because the server read the "/" as a new part of the address. The
  three generator routes now take the whole number (`{unit_id:path}` in `app/main.py`).
- **Engine model read as a fault code**: "1104D-E44TAG" was taken as fault code E44 (when the quick
  topic check is off or fails), and the reply check could reject a reply that named the engine model
  ("E44 is not a fault code"). The code patterns in `app/ai.py` (`_CODE`) and `app/engine.py`
  (`_CODE_MENTION`) no longer match inside a longer name, and the "unknown E-code" check
  (`engine.unknown_codes`) runs only where the fault list has E-codes (the lift), not on generator
  alarm names.
- **Alarms lost their saved tree once a part manual matched**: since the SmartGen, Stamford and AVR
  fault lists were added, a generator with such a part in its record treated an alarm those lists do
  not have ("Over Crank") as "not in this controller's list": no saved tree, so the next case of it
  did not start the same way. New `engine._alarm_as_problem`: for every module except the lift, an
  alarm not in the machine's lists is saved under its name like a problem (as before when there was
  no list). And a part manual's alarm whose fault has no saved tree yet ("Low Oil Pressure Shutdown"
  of a SmartGen) now starts from the matching known problem's tree when the quick check recognises it
  ("Low oil pressure shutdown" starter tree), so the same fault starts the same way on every make.
  Real AI test: the SmartGen case started from that tree and its first opening question. The lift is
  unchanged (E42 test).
- **Maintenance "OK" forever**: a service logged without the hour reading made an hours-only task
  (for example "every 2000 h") show OK for ever. It now shows "অজানা: running hours লেখা নেই (Hours
  not recorded)" (`maintenance.due_list` status `unknown`; the AI's note and `/admin/units` count it).
- The service date in the 🔧 form is today's date on the phone; it was the UTC date (before 6 am
  in Bangladesh it showed yesterday) (`static/app.js`).

### Added: five more generator manuals (Nahid, 16 Dec: "search the not searched documents")
- Searched worldwide for the documents marked "not searched yet". Public copies from the maker, a
  dealer or a generator maker were added with `scripts/update_knowledge.py generator` (entries in
  `modules/generator/sources.json`; the PDFs stay on this computer, never in git):
  SmartGen HGM6100N series controller (34 warnings and shutdown alarms), Mecc Alte DSR digital
  regulator rev. 08 (8 alarms), Marathon SE350 regulator (official, no fault list), Stamford
  UC224 / UC274 alternators UCH-027 (17 AVR fault-finding entries for SX460, SX440, SX421, MX341,
  MX321), Perkins 2506D-E15TA engine with its maintenance schedule
  (`modules/generator/maintenance/perkins-2506d.json`, 40 tasks, NEEDS REVIEW).
- Not added: copies only on document-sharing sites (Scribd, ManualsLib, ...: uploaded by users),
  SmartGen's own site (no direct file), Stamford AS440 (no file on Stamford's page), Marathon
  DVR2000E (dead link). `docs/GENERATOR_MANUALS.md` lists what is prepared and what is not.
- Review page for the client (claude.ai artifact): manual lists updated, the document form removed
  (Nahid collects documents himself), the lift fault-code question removed, a free "anything else"
  box added, and both Perkins schedules to review.

### Changed: the demo gets a PERMANENT phone link (Tailscale Funnel) and a new access code every start (Nahid, 16 Dec)
- `scripts/start_demo.py` / `START_DEMO.bat`: the phone link is now Tailscale Funnel, an https
  address that never changes (`https://<TAILSCALE_NAME>.<account>.ts.net`), needed for the
  installed phone app. First start only: Tailscale is installed (Windows: the official installer
  after a Y/n question, signature checked; Linux: Tailscale's static programs in `tools/tailscale`,
  checksum checked, run as the user in userspace mode, login kept in `data/tailscale`), the
  computer joins an account (with `TAILSCALE_AUTHKEY` from .env without a browser, else by signing
  in once in the browser) and Funnel is switched on once per account (its page opens). The script
  restarts the Funnel step when the permission arrives, reads the address from Tailscale's status
  (the command prints it only to a terminal), and says "ready" only after checking the link.
- Backup: when Tailscale cannot be used, or `DEMO_LINK=cloudflare`, the old Cloudflare Quick Tunnel
  (changes every start). Why a backup: Tailscale needs the install, a sign-in and Funnel (still
  "beta"); Cloudflare's own Quick Tunnel failed today (addresses never published).
- A new `ACCESS_CODE` on every start (written to .env). The app (`static/app.js`, `index.html`):
  when a code that worked gets 401, the code screen says "MAD AI আবার চালু হয়েছে, তাই অ্যাক্সেস
  কোড বদলেছে ..." and after the new code the open case continues where it was.
- New settings in `.env.example`: `DEMO_LINK`, `TAILSCALE_AUTHKEY`, `TAILSCALE_NAME`.
  `scripts/make_client_zip.py` asks (optional) for a Tailscale auth key and the computer's name.
- `port_free` no longer reports a port as busy because of connections of a just-stopped run.
- The link page, client guide (`docs/client-guide/`), `CLAUDE.md` and `docs/BUILD_PLAN.md` say the
  link is permanent and the code changes. Tested on Linux (Nahid's computer); not yet on Windows.

### Plan: self-update later with accounts; sound and video (Nahid, 16 Dec)
- `docs/PLAN_V3_MODULES.md`: no self-updating knowledge for now; with user accounts an admin runs
  the update from the admin screen, which first shows what it will search for and the approximate
  cost. Video skipped; sound: the API takes no audio, so technicians describe sounds in words.

### Fixed: "Case report / PDF" on iPhone ended on the start screen (Nahid's phone test, 16 Dec)
- The button opened a blank tab and filled it in after asking the server; on iPhone the app tab
  pauses as soon as the new tab shows, so the report never arrived. Now the report is a real page,
  `GET /report/{case_id}?code=<access code>` (`app/main.py`; a link cannot send the code header),
  opened straight from the tap (`static/app.js`). The page has Print / Save as PDF, a Close
  button and a one-line PDF hint for Android and iPhone (`app/report.py`).

### Added: a "working" window while a case is finished (Nahid's phone test, 16 Dec)
- After "Finish case" the AI writes the case summary (5-20 s); only a small grey "MAD AI ভাবছে…"
  showed, so the app looked frozen. Now a centred window with a spinner says "কেস শেষ হচ্ছে: MAD
  AI সারাংশ লিখছে… একটু অপেক্ষা করুন" (English in English cases) until the summary is there; it
  cannot be closed by mistake. `busy()` / `notBusy()` in `static/app.js`, `#busyDialog` in
  `static/index.html`, spinner in `static/style.css`. The delay itself is the AI call, not the link.

### Changed: record form explains the yellow "টেকনিশিয়ান" label only when it is shown (Nahid, 16 Dec)
- The sentence "টেকনিশিয়ান = কেসে টেকনিশিয়ান বলেছেন (এখনো যাচাই হয়নি)" was always shown and
  read as confusing on a record without such fields. Now it appears only when at least one field
  was filled from a case (`static/index.html` `#unitSrcKey`, `openUnitRecord` in `static/app.js`).

### Fixed: three problems from Nahid's phone test of a generator case (16 Dec)
- **Reply failed with "undefined is not an object (r.messages.filter)".** The free test link
  (pinggy) put its own warning page in front of the phone browser's request, so the app got a web
  page instead of its answer (nothing was saved, no AI call). `api()` in `static/app.js` now sends
  `X-Pinggy-No-Screen` (skips that page; other links ignore it) and, whenever an answer is not the
  app's own JSON, shows "সংযোগে সমস্যা ... reload" instead of breaking.
- **Some questions had no Yes / No buttons.** Starter trees had double questions saved as text
  (generator "engine does not crank": "display চালু থাকে এবং কোনো alarm ... দেখায় কি?"); the
  technician typed "na" and the AI could not tell which half it answered. Split into single
  Yes / No or number questions: generator engine-does-not-crank, breaker-trips-when-load-is-applied
  (voltage and frequency now two number questions), no-output-voltage, unstable-frequency;
  lift door-fails-to-open-fully, encoder-signal-fault. Two generator trees were in romanised Bangla
  (engine-starts-then-stops, low-power-and-black-smoke-on-load): rewritten in Bangla script.
  `scripts/make_starter_trees.py`: new rule "never two questions in one".
- Corrected starter files reach existing databases: `knowledge.load_starter_trees` adds a changed
  starter file as the next tree version, only while the newest version is still the active starter
  (never over a tree learned from cases or switched off). `db.newest_tree`. Checked on a copy of the
  real database: 8 trees updated, a second start changes nothing.
- **"Answer in English?" squeezed the first message.** The link floated beside it; now it has its
  own line and the message keeps its full width (`static/style.css`).

### Fixed: projects and history only of the chosen machine type (Nahid's phone test, 16 Dec)
- With Generator chosen, the start screen suggested lift projects, said "earlier cases in this
  project" counting lift cases, and the 🕘 history listed lift cases too. Now each type has its own
  projects and history: lift, generator, and later heavy equipment and home.
- `/api/projects?module=` and `/api/history?module=` (`app/main.py`); `db.list_projects(module)` and
  `db.list_cases_brief(..., module=)` (`app/db.py`). The start screen asks for the chosen type's
  projects again whenever the type changes; the history shows the open case's type when opened
  from a case, else the type chosen on the start screen, and its title names the type
  (`static/app.js`, `static/index.html`). The AI's first note already used only the same type's
  earlier cases (`db.project_cases(..., module=)`); unchanged.

### Plan: launch on the client's own computer with a fixed free link (Nahid, 16 Dec)
- `docs/BUILD_PLAN.md` Milestone 5 rewritten: no domain or paid hosting for the prototype; the
  client's office computer runs MAD AI; Tailscale Funnel gives a fixed https link (the Cloudflare
  Quick Tunnel link changes every start and failed on 16 Dec); installable Android home-screen app;
  final testing checklist.

### Changed: no company-specific defaults; MAD AI is for any user and company (Nahid, 15 Dec)
- The client is building MAD AI for general use, in any country, not only for his own business.
- Manufacturer email signature: no default company any more (`ESCALATION_SIGNATURE` empty in
  `app/config.py` and `.env.example`). The email is signed with the technician's name from the
  case and "[please fill in: company and phone]", or with the signature set in `.env`.
- Lift workflow `workflows/error_code.v2.md`: the example email ends with "<the technician's name
  and company>" instead of the client's company (v1 is kept, as always).
- Generator brand suggestions without the client's own brand; examples neutral: project
  "Central Tower, Lift 2" / "Central Hospital, Factory 2", Product Number "G-0123"; the maintenance
  window says "company policy" instead of the client's name; docs reworded (the client's equipment
  only decides which manuals come first).

### Added: starter trees for the 10 most common lift faults, from the Smile3000 manual (15 Dec)
- Nahid's decision: starting from checked-quality trees helps more than it hurts; they grow
  anyway. `modules/lift/trees/*.json`: door lock opens while running (E42), door lock fault (E53),
  safety circuit open (E41), door fails to close (E49) / open (E48), leveling signal fault (E22,
  also E30, E50), drive overcurrent (E01, also E04, E12), encoder signal fault (E38, also E17), brake
  contactor feedback (E37), limit or slow-down switch fault (E45, also E43, E44). Chosen as the
  faults most common in lift practice (no field statistics yet: ask the client which codes are
  most frequent).
- Each is built from the manual's own fault entry first (causes marked "this_manual", page noted
  in the file), then real-world causes the manual does not list; controller-neutral, because one
  tree serves every controller whose code means the same fault. 8 to 14 causes, 5 opening
  questions in Bangla script.
- `scripts/make_starter_trees.py lift --equipment smile3000 --codes ...` (Sonnet 5.5, 0.23 US
  dollars for 10). Its instructions now demand Bangla script (a first run wrote romanised Bangla),
  never naming the fault code in the opening questions, and power-off checks first; one question
  in the E42 tree was edited by hand to drop the code and Smile3000's subcode values.
- Loaded like the generator starter trees: only for faults without a tree yet. All 30 lift test
  cases pass with them (12 instead of 14 US cents).

### Added: import (merge) another computer's exported data (Nahid's request, 15 Dec)
- The client tests on their own laptop; what their copy learns must come back. "Export data"
  already holds the whole database; now it can be merged into this one: admin page → "📥 Import"
  (upload the export zip) or `python scripts/import_data.py <zip>` (`app/merge.py`).
- Rules: their cases come over with the whole chat, evidence, state, feedback and experience (a
  case they continued after an earlier merge replaces the older copy); problem trees: the same
  version is reused, a new or different one is added as the next version of that fault's tree
  (nothing here is overwritten, links from cases are renumbered); knowledge rows: new or newer
  ones; generator records: per field, the newer value wins; service log, missing information, new
  checking methods: added when not there; reviews: the newer decision wins; translations: added.
  Old 👍/👎 ratings are not moved.
- Safe: this database is copied to `data/backups/before-merge-<time>.sqlite3` first; the merge is
  all or nothing; merging the same export twice changes nothing; an older database copy is first
  brought to this version's tables.
- Tested with two test databases (ours and a client's with a different learned E42 tree, a
  generator case, record fields, a service and missing information): both cases merged, the
  client's tree became version 2, the record merged per field, no broken tree links, the second
  import changed nothing, a case continued on the client's side was updated.

### Fixed: named alarms on machines without a fault list now get a saved tree (15 Dec)
- Seen in the starter tree test: on a generator without its controller's manual, an alarm named in
  words ("Low oil pressure", "High temperature") ran as an error-code case without a fault list
  entry, and then no tree was saved, so later cases of it had no standard start.
- `app/engine.py`: when the case's machine has no fault list at all, such an alarm is saved like a
  problem without a code (under the AI's problem name, or the alarm text), and the next case
  finds it by the alarm text or as a known problem. The AI's note says "there is no fault list for
  this machine yet ... treat it as the problem". Machines with a fault list (the Smile3000 lift) are
  unchanged: an unknown code is still "not in this controller's fault list".

### Added: starter problem trees for 10 common generator problems, after a test (15 Dec)
- Test (Nahid's request): 10 common generator problems without a fault code
  (`tests/starter_tree_cases.json`), each run as a first case 3 separate times, without and with
  starter trees (Haiku, effort high):
  - without: the first 3 questions were never the same across the 3 runs (0 of 10 problems), the
    trees had 6 to 14 causes, about 35 s and 0.75 US cents per first case;
  - with: the same first 3 questions in all 3 runs for all 10 problems, the same tree, about 17 s
    and 0.46 US cents per first case; the questions were at least as practical (low oil pressure:
    oil level, oil condition, then real pressure with a mechanical gauge).
  - Also seen: without a manual, an alarm named in words ("high temperature", "low oil pressure")
    sometimes ran as an error-code case without a fault list, and then no tree was saved at all
    (2 of the 10 problems in some runs), so later cases had no standard start either. The starter
    trees cover those two.
- `scripts/make_starter_trees.py <module> --cases <file>`: makes one starter tree per named problem
  (5-10 causes with checks, 2-5 opening questions in Bangla) with the stronger model, using the
  component records as background (0.23 US dollars for 10). Files in
  `modules/generator/trees/*.json`, editable; they need a person's review.
- `knowledge.load_starter_trees()` at start-up (and in `run_tests.py`): a starter tree becomes
  version 1 of its problem's saved tree only when that problem has no tree yet (`db.has_tree`), so
  a tree learned from real cases is never replaced. The quick check then recognises the problem
  and every case of it starts from that tree.

### Fixed: the demo did not start when port 8000 was taken on the laptop (15 Dec)
- `START_DEMO` stopped with "error while attempting to bind on address ('127.0.0.1', 8000): only
  one usage of each socket address" when another program (or a stuck old process) held port
  8000 (Nahid's test of the check build). The check before only caught a running MAD AI.
- `scripts/start_demo.py` now checks whether the port is free (`port_free`) and, when 8000 is
  taken, uses the next free port (8001, 8002, ...) and says so; the QR page, the admin link and
  the tunnel follow it. A running MAD AI on 8000 still gets "close the other MAD AI window".

### Added: admin overview of all generators (14 Dec)
- `/admin/units` ("Generators (records and maintenance)"): every generator by project with its
  record (technician-given fields marked), number of cases, the part manuals that fit it, and its
  maintenance (overdue / due soon / never recorded / no schedule).
- Lift regression check after the module changes: all 30 lift test cases passed the automatic
  checks (30 of 30; the last run before was 28 of 30), Haiku, 14 US cents.

### Added: preventive maintenance for generators (plan M1-M6, generator spec Part 29.8, 14 Dec)
- **Schedules as files** (`modules/generator/maintenance/<id>.json`, `app/maintenance.py`): one
  per engine family / model, with `match` (which records it fits), source (manual and pages) and
  tasks: item, the operation as printed ("Inspect/Adjust/Replace" stays one task, operation
  inspect: an inspection is never shown as a replacement), the interval as printed and as hours /
  months / days ("whichever comes first"), materials, page. "When required" tasks have no due
  date. `"policy": true` marks a client's own policy (never shown as the maker's). Review on
  `/admin/maintenance` (NEEDS REVIEW until approved; an edited file needs review again).
- **Service log** (table `service_log`) per generator: date, running hours, tasks done, parts and
  quantities, technician, notes. Logging a service also updates the record's running hours.
- **Due list**: each task's next due from its last logged service: overdue / due soon (50 h or 14
  days) / OK / no service recorded / when required; worked out when asked (no background job).
- **Screens**: start screen, chosen generator: "🔧 রক্ষণাবেক্ষণ (Maintenance)": the schedule and
  its status, the due list (tick what was done), date, running hours, parts, notes, history.
  Generator cards show "🔧 N overdue" / "due soon".
- **AI**: the case's first note lists the generator's overdue and soon-due maintenance as a clue.
- **Extraction** (`scripts/extract_maintenance.py`): copies a manual's maintenance interval
  schedule into a schedule file (Sonnet, a few US cents; copies, never invents);
  `update_knowledge.py` runs it when a source gives `maintenance_pages`. First schedule: Perkins
  1104D (Operation and Maintenance Manual SEBU8325-01, page 50, a public copy from a pump maker's
  site): 38 tasks, NEEDS REVIEW. A first try split "Inspect/Adjust/Replace" into three tasks
  ("replace V-belts daily"): fixed before saving.
- Routes: `/api/units/{module}/{id}/maintenance`, `/api/units/{module}/{id}/service`; the generator
  list includes each generator's maintenance counts.

### Fixed: the "Add Product Number" row on the start screen (14 Dec)
- The Product Number box was squeezed and the "যোগ করুন (Add)" button took the whole width
  (seen on a phone-size screenshot of the start screen). `static/style.css`.

### Fixed: test runner; first generator test run (14 Dec)
- `scripts/run_tests.py` had a missing bracket since the module change (G1): it did not start.
  Fixed. Two checks made generator-aware: a code like "SPN 100 FMI 1" may come back as code
  "SPN 100" + subcode "FMI 1"; only unverified page references count as "pages verified"
  failures, not the AI's own honest "যাচাই হয়নি" about a fact.
- First run of the 17 generator cases (Haiku, effort high, 11.5 US cents in total): all
  emergency, question and off-topic cases right; every fault case built a tree first and asked
  one thing at a time. Examples: implausible 95 °C checked with an IR thermometer and the
  jacket-water heater; SPN 100 FMI 1 checked with a mechanical oil pressure gauge before the
  sensor; high voltage: frequency, then an independent 3-phase measurement, the AVR last; no
  invented oil change interval; no AVR purchase before a test. Report: tests/results (not in git).

### Changed: test mode has generator answers (14 Dec)
- With `MOCK_AI=1` a generator case gets canned generator answers (`ai._mock_generator_reply`):
  an engine tree, a Yes/No, a number and a PASS / FAIL test, then a cause, a repair, the check
  after the repair and the end, so every new generator screen can be clicked through for free.
  Lift cases keep their canned E42 answers.

### Added: the knowledge update script (decision 1: the "Mother AI" as a script, 14 Dec)
- `scripts/update_knowledge.py <module>` with the editable source list
  `modules/<module>/sources.json`: downloads new public documents (and with `--check` files that
  changed on the site, keeping the earlier edition as `.previous.pdf`), puts each in its folder
  with its `equipment.json`, runs `prepare_manual.py`, the fault list extraction (when the source
  names the alarm pages) and the page pictures, and lists the open missing information from cases.
  It refuses anything that is not a PDF (login or error pages): documents behind a login are
  downloaded by hand. `--dry-run` shows what it would do. First source: the Leroy Somer R250 AVR.

### Added: new checking methods from technicians, approved by a person (plan G9b, 14 Dec)
- Generator feedback form: "নতুন কোনো পরীক্ষার পদ্ধতি পেয়েছেন?" (optional, with 🎤): a way
  to check a part the technician found (spec Part 19.2). It goes to the admin page
  `/admin/findings` ("New checking methods (approve)"); approved methods become knowledge rows
  (kind "method", source "field:<case> (approved)") that the AI finds with `search_knowledge`
  as field experience, never as a manufacturer fact. Table `field_findings`, in the export.

### Added: generator test cases (plan G10, 14 Dec)
- `tests/cases.json`: 17 generator cases tg-01 to tg-17 from the client's acceptance list
  (spec Part 26): cranks but no start, fuel filter, fuel pump, air in fuel, injector, implausible
  temperature reading, sudden high voltage, harmonics, CAN ECU alarm, SPN/FMI code, gas engine,
  HFO, synchronisation, the technician's own diagnosis (AVR), an emergency (fuel on hot exhaust),
  an oil change interval question and off-topic. A case can give `"module"` and the generator's
  `"record"`.
- `scripts/run_tests.py`: runs each case on its module's equipment (a generator case gets a test
  Product Number with the case's record); `--module generator` runs only those.
- Test-case collector form (`docs/testcase-collector/index.html`): "জেনারেটর (Generator)" as
  equipment with brand / model; "Copy all as JSON" adds `module`. (The hosted form must be
  published again to show it.)

### Added: case statuses and the case report (plan G9, 14 Dec)
- Generator cases end with the spec's statuses (Part 20.2): Resolved / Temporarily resolved /
  Partially resolved / Unresolved / Awaiting specialist tools / Awaiting manual / Requires
  manufacturer assistance (`module.json` "case_statuses"), plus "Tested after the repair, running
  and on load?" (Part 25.7). Resolved without that test counts as partly solved for learning
  (experience), so a replaced part alone never teaches that the fault was solved. Lift feedback
  is unchanged (Yes / Partly / No). Database: `feedback.status`, `feedback.verified`.
- "📄 রিপোর্ট দেখুন / PDF (Case report)" on the end screen (`app/report.py`,
  `/api/cases/{id}/report`): a printable closure report or unresolved problem report made from the
  case record, without an AI call: case and status, the machine's record, the complaint, the
  problem tree grouped as confirmed / suspected / eliminated / not checked yet (a suspected cause
  is never shown as confirmed), checks, readings and test results in order, repairs, the
  technician's real cause, missing information, unverified internet findings, the manual pages
  read, the summary. "Print → Save as PDF" on the phone makes the PDF.

### Added: missing information list and earlier internet search for generators (plan G8, 14 Dec)
- New answer field `missing_info` (generator only): facts about this exact machine the AI needed
  and could not find. They go on a list (table `knowledge_gaps`, admin page `/admin/gaps`:
  "Missing information (manuals to find)", mark found / ignore) with the generator's make and
  model: the to-do list for the next manual research. In the report and the export
  (`knowledge_gaps.json`).
- Generator cases may use the internet search for a missing fact about the exact machine before
  asking the technician for a document (spec Part 17.2), still at most twice per case and always
  marked unverified (`module.json` "internet_early"). Lifts keep the last-resort rule.

### Added: manuals per generator part, matched to the generator's record (plan G7, 14 Dec)
- A part manual (controller, AVR, engine, alternator, ...) is a folder in `manuals/` whose
  `equipment.json` has `"component"` and `"match"` (for example `[{"controller_model": "7320"}]`).
  A generator case automatically uses every part manual that fits its record (`manuals.case_ids`):
  `search_manual` scope "this", `read_pages`, the fault codes and the report use them. When a
  manual becomes available (record filled before or during the case) the AI's note announces it
  once with its table of contents. Part manuals are not shown on the start screen.
- `scripts/extract_fault_codes.py` reads the folder's module: generator manuals get generator
  wording (alarms by name such as "Low Oil Pressure", SPN / FMI codes, AVR fault tables) and
  generator fault categories; shared fault names are reused only within the module.
- `docs/GENERATOR_MANUALS.md`: how to get, place and prepare a generator manual, with the list of
  first documents (DSE and ComAp need a free account on their sites; nothing is downloaded around
  a login).
- Tested with the Leroy Somer R250 AVR manual (4067 en, a distributor's public copy; kept locally,
  not in git): 6 fault entries; a real AI turn on "480 V on a 400 V generator" searched and read
  the R250 fault and settings pages, built a tree with AVR, speed, rotating diodes, sensing wire
  and display error, and told the technician to take the load off and not bypass the protection
  (about 0.6 US cents).

### Added: component knowledge records (plan G6, 14 Dec)
- The spec's "most important development task" (Parts 6-7): one record per generator component
  (about 180, list in `modules/generator/component_list.json`, editable): function, how it works,
  failure modes, symptoms, how to tell it is not this part, a **basic test** with ordinary tools,
  an **expert test** with instruments (steps, PASS, what FAIL means), what it applies to, safety.
  Drafted once by `scripts/draft_components.py generator` (Sonnet 5.5: 158 records in 27 minutes,
  2.36 US dollars) as
  general engineering knowledge without model-specific values; saved as editable files
  `modules/generator/components/<system>.json`.
- Every record starts as NEEDS REVIEW. Admin page `/admin/components` ("Component records
  (review)"): each record in full with ✓ Approve / ✗ Reject / ↺ Needs review (table
  `component_reviews`, in the export). A record edited after approval is NEEDS REVIEW again.
- The diagnosis AI finds the records with `search_knowledge` (generator only; rejected ones
  left out), labelled with their status and "general knowledge".

### Added: answer language Bangla or English (plan G3, Nahid's request, 14 Dec)
- Start screen: "উত্তরের ভাষা (Answer language): বাংলা | English" (default বাংলা, remembered on
  the phone). The case keeps its language (`cases.language`); in a case, "Answer in English?" /
  "বাংলায় উত্তর চান?" switches it from the next reply on (`POST /api/cases/{id}/language`).
- The AI: the per-turn app note says "Language: the technician chose English" (or that the
  technician switched back to Bangla); the fixed instructions are unchanged, so caching keeps
  working. The problem tree stays short English in both.
- Saved opening questions of a fault are shown in the case's language: a tree written in the
  other language is translated once by a small AI call (Haiku) and the translation is kept
  (table `translations`), so every case of the fault still starts with the same questions in the
  same order. New trees remember their language (`trees.lang`).
- English versions of the app's own texts: answer buttons (Yes / No / Done / Problem / PASS ...),
  the shown tap answer, the welcome message, "Why?", "Listen", the off-topic reply, the case
  summary (written in English for an English case).
- Voice: speech recognition and read-aloud in English (en-US) for English cases; English voice
  input also works on iPhone, so the 🎤 is shown there in English mode.
- Screen labels stay Bangla with English in brackets (a full English screen comes with the
  settings menu). The manufacturer email stays English.
- Files: `app/db.py`, `app/engine.py`, `app/ai.py`, `app/main.py`, `static/`.

### Added: every generator has its own Product Number, record and history (plan G2, 14 Dec)
- Start screen, Generator: "৩. জেনারেটর (Product Number)": the project's generators as cards (brand,
  engine model, kVA, number of cases); type a Product Number and "যোগ করুন (Add)" to add one. A
  generator case needs a Product Number (the client's spec Part 3.2). Spaces and capitals do not
  matter ("hems-g-0123" = "HEMS-G-0123").
- **Record form** ("রেকর্ড দেখুন / লিখুন"): the fields of spec Part 4 (fuel type, generator,
  engine, fuel system, alternator, AVR, controller, ATS, ratings with kVA and kWe apart), with
  suggestions from the brand lists. Every field is optional. Fields a technician gave in a case
  are marked "টেকনিশিয়ান".
- **Easy to update** (Nahid's request): the fields are in `modules/generator/record.json` and the
  brand lists (engines, alternators, AVRs, controllers, fuel systems, ...) in
  `modules/generator/catalog.json`; adding a make or a field needs no code change. The form accepts
  any value, not only the listed ones.
- **The AI** gets the record and this generator's own earlier cases in the case's first note
  (other machines of the project are listed apart), with the important fields still unknown. It
  never asks for a known field. New answer field `record_updates` (generator only): facts the
  technician states (engine model, fuel type, ...) are saved to the record as "technician report";
  a value from the office form is never overwritten, a different answer is kept as evidence.
- Database: new table `units` (module, Product Number, project, name, record with the source of
  every field); `cases.unit_id`. History list and case bar show the Product Number. "Export data"
  has `units.json`.
- Files: `app/db.py`, `app/main.py` (`/api/units`), `app/modules.py`, `app/engine.py`, `app/ai.py`,
  `modules/generator/` (`module.json` "units", `record.json`, `catalog.json`, `prompt.md`),
  `static/`.

### Added: modules (Elevator, Generator) and the first Generator module (Nahid's request, 14 Dec)
Plan: `docs/PLAN_V3_MODULES.md`, steps G1 (module layer), G4 (generator workflows) and G5
(generator safety and topic filter); the client's "MAD AI generator module" specification.
- **Module layer** (`app/modules.py`, `modules/<id>/module.json`): every kind of equipment is a
  module with its own AI instructions, workflows, manuals and learned knowledge. A generator case
  never uses lift knowledge and the other way round. New modules (VFD, heavy equipment, ...) are
  added as a folder, without code changes.
- **Lifts unchanged**: the lift keeps its instructions in `app/prompts.py` word for word (checked
  against the previous version), the same tools, the same answer format, its workflows in
  `workflows/`. Old cases and data count as lift data.
- **Start screen**: "যন্ত্রের ধরন বাছুন (Type)": Elevator / Generator (shown when more than one
  module has equipment; the choice is remembered on the phone). The safety notice, the project
  placeholder and the red emergency button's text follow the chosen module (or the open case's
  module). The page still holds the lift text, so the red button works without the server.
- **Database** (`app/db.py`): a `module` column on cases, experience and knowledge (old rows:
  lift). Saved trees of other modules get the module in front of the fault id
  ("generator:p-engine-cranks-but-does-not-start"), so a generator fault never shares a tree with
  a lift fault. Project history, experience, known problems and knowledge search are per module.
- **Workflows**: stored per module; lift kinds keep their names ("rules"), others get the module
  in front ("generator/rules"). `knowledge.load_workflows` reads every module's folder.
- **Manuals**: `equipment.json` gets `"module"` (lift when missing) and `"general": true` for an
  "any make" entry that needs no manual of its own. `search_manual` scope "other" and the name
  groups only use manuals of the same module. New `manuals/generator-any/` ("জেনারেটর (যেকোনো
  মডেল)"), kept in git (`.gitignore` exception).
- **Generator module** (`modules/generator/`): `module.json` (workflow kinds rules, error_code,
  engine, electrical, control, general; internet sites of generator, engine, alternator and
  controller makers; off-topic reply; safety notice; emergency text for fire, fuel or gas leak,
  shock, carbon monoxide and injury); `prompt.md` (a generator engineer's instructions with the
  same answer format: know the fuel technology first, test before repair, basic tests before
  expert tests, sensor readings checked against reality, never invent values, passwords or
  programming steps, kVA is not kWe, ask for one specific document; generator safety: no loosening
  of high-pressure fuel lines on a running engine, no flame for gas leaks, no bypassing
  protections, isolation against auto start and backfeed); `topic.md`, `internet.md`, `summary.md`,
  `escalation.md`, `match_cause.md`; six workflows in `modules/generator/workflows/`.
- **Test results** (generator spec Part 14.1): new answer type `test` for generator cases: buttons
  PASS / FAIL / অনিশ্চিত (Inconclusive) / প্রযোজ্য নয় (N/A) / পরীক্ষা করা যায়নি (Not tested).
  PASS or FAIL can go on to the next question without the AI (call_if); the others always go back
  to the AI. Lift cases do not have it.
- Admin knowledge tables page: one section per module. Manufacturer email record: "Equipment"
  instead of "Controller" for generators. `scripts/run_tests.py` uses the equipment's module.
- Tested: lift and generator cases in test mode (start, message, tap answers, PASS / FAIL, email,
  admin page); one real AI turn on a generator case ("cranks but does not start", Haiku, about half a US
  cent): engine workflow, a 9-cause tree, first question the engine model and injection type.

### Changed: MAD AI is for any country; the first release is in Bangladesh (Nahid's request, 14 Dec)
- Two new settings (`app/config.py`, `.env.example`): `COUNTRY` (default `Bangladesh`) and
  `EMERGENCY_NUMBER` (default `999`). Change them when the app is set up for another country.
- The AI's instructions (`app/prompts.py`) no longer say "technicians in Bangladesh". The diagnosis
  instructions say MAD AI is for any country and that this app is set up for `COUNTRY` (the site is
  assumed to be there unless the technician says otherwise). In an emergency the AI gives
  `EMERGENCY_NUMBER` instead of a fixed 999. The summary, internet search, manufacturer email,
  real-cause matching and topic filter instructions no longer name a country. Both values are filled
  in once at start-up, so prompt caching still works.
- Internet search (`INTERNET_SYSTEM`): new rule to use sources from any country and never limit the
  search to one country or region.
- Workflows: new `workflows/rules.v2.md` (copy of v1): "call 999" became "call the local emergency
  number". New cases use v2; cases started earlier keep v1.
- Red emergency button (`static/index.html`, `static/app.js`, `/api/config` in `app/main.py`): the
  number shown and dialled comes from `EMERGENCY_NUMBER`. The page still has 999 written in it, so
  the button works even if the server cannot be reached.
- Not changed: the manufacturer email's signature (`ESCALATION_SIGNATURE`, the client's own company
  address), Bangla as the app's language, Bangla speech recognition (`bn-BD`).
- Docs: `CLAUDE.md`, `README.md`; new plan `docs/PLAN_V3_MODULES.md` (modules with Generator next,
  Bangla / English choice, user profile notes, the global rule for manual and parts research).

### Fixed: the app froze for everyone while one AI answer was being made (13 Dec)
- Since version 1.0, a typed or spoken message was answered inside the web server's main loop:
  while the AI worked on it (10-30 s), every other technician waited, even for tap answers and
  for opening the page. So only one typed message could be answered at a time.
- Now the message is answered in a worker thread (`await run_in_threadpool(...)` in
  `send_message`, `app/main.py`); many technicians are answered at the same time.
- Tested with a 3-second fake AI and 3 messages at once: before, the answers came after 3, 6
  and 9 s and opening the app waited 8.5 s; after, all 3 came after about 3 s and the app opened
  at once. The next limit is the API account's rate limit (lowest level about 50 AI calls a
  minute, roughly 10-15 technicians working at the same time).

### Changed: no assistant name in the project (Nahid's request, 13 Dec)
- Commit history rewritten: the automatic "Co-Authored-By" line removed from all 21 commits that
  had it, and one commit message reworded. Commit IDs changed (the old history is kept in a backup
  file outside the project: `mad-ai-history-backup-20261213.bundle`); the version tags moved with
  their commits.
- All wording in files changed to "the AI", "the AI coding assistant", "Anthropic API key",
  "Anthropic Console", "the API's web search". Messages technicians or the client see changed too:
  the demo start window and the client zip script now ask for the "Anthropic API key", and the app's
  error messages say "Anthropic API key is missing or wrong" / "Anthropic API account has no credit".
- Test case ids renamed `claude-01` … `claude-30` -> `tc-01` … `tc-30` (`tests/cases.json`,
  `scripts/run_tests.py`, README).
- An invisible page tag removed from the client guide.
- Kept, because the app or tools need them exactly: the model IDs, the project notes file name,
  the install link and command in START_HERE.md, and the hosted test-case form's platform code.
- New rule in the project notes: never write the name, never add attribution lines to commits.

---

## Version 3.0 (13 December 2026): the owner's workflow system
Client zip: `mad-ai-client_V3.zip`. Commits `d485226` … `b9e55c6` (tag `v3.0`).
Built from the client's document "MAD AI add 1", Module 1 (Operating Specification), with Nahid's
decisions; the full plan and the decisions are in `docs/PLAN_V2.md`.

### How a case works now (the big change)
- **The app is the conductor, the AI is the engineer.** The app keeps each case's workflow,
  stage, problem tree and every answer; before every AI reply it adds a note (a hidden "system"
  message) with the stage, this controller's manual entry for the fault code, the saved tree and
  its opening questions, the status of every cause, the project's earlier cases and the fault's
  experience. (`app/engine.py`)
- **The AI answers in a fixed form (JSON), not free text**: workflow, stage, the facts it recorded
  from the technician, new causes and cause status changes, one short statement ("say"), the
  fault's opening questions and an ordered list of questions or instructions ("asks"), each with
  its answer type, a "call me back if" condition, a "why" and the causes it is about.
  (`ai.TURN_SCHEMA` in `app/ai.py`)
- **Stages** follow the client's 11-stage error code workflow: confirm, investigate, root cause,
  repair, verify, recovery, escalate (plus answer for general questions and emergency).
- **One question or one instruction at a time.** The technician answers with big buttons:
  হ্যাঁ / না, a number box, ✓ হয়েছে / ✗ সমস্যা for repair steps, and জানি না / পারছি না. A tap
  that does not meet the question's "call me back if" condition shows the next question at once
  **without an AI call** (instant, free). Typing or speaking a message always works too; the AI
  then re-plans. (`static/app.js` askTools, `engine.handle_answer`)
- **কেন? button** under each question shows why it is asked. Reasoning and possible causes are
  not shown otherwise (Nahid's decision).
- **The app checks the owner's rules** on every AI reply and makes the AI answer again (once, with
  the rule named, never shown to the technician) when one is broken: no investigation questions
  before a problem tree exists (rule 1); no repair steps before a cause is suspected or confirmed
  (rule 2); a new tree needs opening questions; a diagnosis reply must always give the next step
  (a case never stalls); every fault code the reply names must exist in this controller's fault
  table. (`engine.rule_problems`, `engine.unknown_codes`)
- **Evidence is only ever added to** (client's rule 3): every message, answer, recorded fact,
  cause change, stage change and internet search is stored in order. (`evidence` table)

### Same fault, same start (Nahid's main wish)
- The first case of a fault saves its **problem tree** (4-8 general causes, each with its source
  and the check that tells it apart) and 2-5 **opening questions**, in general words for any lift.
- Every later case of that fault starts from the saved tree, and **the app itself** shows the
  opening questions not yet answered, in the saved order. Tested: the same E42 problem 5 times gave
  word-for-word the same first questions 5 out of 5.
- Trees are stored under a **shared fault name** (for example "Door lock circuit opens while
  running"), not under a code, so another controller's code for the same fault uses the same tree.
- Problems without a fault code ("door does not close fully") are named by the AI and saved the
  same way; the quick check before each message recognises a known problem.
- A question about a code ("E42 মানে কী?") gets a short answer and the diagnosis starts at once
  (Nahid's decision).

### Learning from finished cases
- **Experience table**: at "finish case" each case records the fault, the causes found and the
  repair steps done; the feedback adds solved yes / partly / no and the technician's real cause.
  Later cases of the fault are told which causes were really the cause how often, and check those
  first. (`engine.on_close`, `engine.on_feedback`)
- A cause a case found that the saved tree did not have makes a **new tree version** (older
  versions are kept). The technician's real cause is matched to the tree by a small AI call; when
  it is new, it is added as a general cause. (`ai.match_real_cause`)
- Solved physical or electrical cases add a row to the knowledge tables; solved general questions
  add an Other Question row.

### Workflows (owner's process)
- The client's workflows are files in `workflows/` (rules for all, 11-stage error code, physical
  incl. mechanical, electrical, general question), version 1 each. Every version is stored in the
  database at start-up and never changed; a new file `<kind>.v2.md` becomes the active version;
  an old version is restored by copying it to the next number. Workflows are **not shown** on any
  page (Nahid's decision). A case keeps the workflow versions it started with.

### Knowledge (the client's two sources)
- **Fault code lists from the manual** (`scripts/extract_fault_codes.py`): the Smile3000 fault
  table copied word for word (55 codes, 157 causes; 12 more codes are "Reserved"), each with a
  shared fault name. Admin page "Fault codes from the manuals".
- **Knowledge tables** (the client's Parts, Physical Problem, Electrical / Electronics / Circuit
  and Other Question tables) in one `knowledge` table; filled from the manual
  (`scripts/extract_knowledge.py`: 134 problem rows, 51 parts) and from solved cases. Admin page
  "Knowledge tables".
- **Name groups**: names that mean the same thing ("MCB" = "main control board" = "motherboard");
  every search also looks for the other names.
- New AI tool **search_knowledge**: the knowledge tables, every controller's fault codes and the
  experience of earlier cases, searched together with the manual.
- **Other controllers' manuals**: the manual search can look in the other controllers' manuals;
  everything from another controller is labelled "ideas only, not this machine's facts".
- **Internet search, the last resort**: a tool the app keeps locked until a fix failed and at least
  70% of the main causes are ruled out, the technician asks ("ইন্টারনেট", "internet", "google"), or
  for a general question; at most 2 uses per case, 3 searches each, only the approved sites in
  `INTERNET_SITES`. Findings come back marked unverified, with source links; bypass or live-work
  advice is left out. (`ai.internet_research`, `engine.internet_allowed`)

### Projects and history
- **Project name is required** at case start; earlier project names appear as tap buttons under
  the box; "Gulshan Tower" and "gulshan  tower" count as one project.
- The AI's first reply in a case sees the project's 5 newest earlier cases (fault, cause found,
  solved or not, real cause, summary).
- **🕘 History button** in the header: every case, open or finished, newest first, filter by
  project; tap one to read its whole chat and summary, then continue it (or reopen it if finished).
  The start screen links to a project's earlier cases.

### Finishing a case
- **← ডায়াগনসিসে ফিরে যান** on the end screen reopens a finished case with its whole chat; the next
  finish writes a new summary and updates (does not double) the experience record.
- **Manufacturer email** (client's stage 11): a button at the end of the feedback page (and under
  an AI reply in the escalate stage) drafts an English technical report and support email from
  the case record only; missing facts are marked "[please fill in: ...]". No project name and no
  case number in it. The box shows "⏳ MAD AI ইমেইল লিখছে…" while it is written; then 📋 কপি করুন
  copies subject and email in one click; "ইমেইল অ্যাপে খুলুন" and (on phones) share. The app never
  sends anything itself. Signature from `ESCALATION_SIGNATURE`.

### How questions are asked (found in testing, now rules for the AI)
- Yes/No questions are always positive, so হ্যাঁ means the named thing happened ("E42 আবার
  এসেছে?", never "E42 আর আসছে না?"; "Continuity পাওয়া যাচ্ছে?", never "Continuity নেই?").
- A check (what is seen or measured) and an instruction (what to do, answered Done / Problem) are
  separate; never an order that ends as a question.
- One thing per Yes/No question; when it matters which one (which indicator, floor, phase) the
  question is asked so the first answer tells it ("কোন কোন indicator জ্বলছে: X5, X26, X27?").
- Never ask what an earlier answer already settles.

### Changed
- AI instructions (`app/prompts.py`) rewritten for the workflow: one question at a time, no causes
  or reasoning unless asked, labels only on stated conclusions, at most about 40 words per
  statement (70 for a general answer), safety rules unchanged.
- The topic check before each message also finds the fault code and a known problem.
- Test runner (`scripts/run_tests.py`) runs through the workflow in a throw-away database;
  `--repeat 5` checks that a fault starts the same way every time; 2 new test cases ("E42 code?",
  "E42 মানে কী?").
- Test mode (`MOCK_AI=1`) follows the technician's answers and marks its replies "(TEST MODE)".
- New **practice mode** (`PRACTICE=1`): the real AI with a separate practice database
  (`data/practice/`), shown as অনুশীলন on screen.
- Data export adds `trees.json`, `experience.json` and `knowledge.json`; `new_test_cases.json` is
  now made from cases whose feedback says not solved or partly.
- Admin pages added: "Saved problem trees and experience" (switch a bad tree version off / on),
  "Knowledge tables". The Bangla client guide, README, CLAUDE.md and build plan describe all of it.

### Removed
- The 👍 / 👎 buttons under every answer (Nahid's decision): feedback only at the end of a case;
  its two text boxes got the 🎤. Old rating data stays in the database.
- Page references after every step and the old reply shape (meaning, causes, steps in one answer).

### Fixed (found by testing)
- The AI once named "E14", which the manual lists as Reserved (a misread table): now every code
  is checked against the fault table.
- A rule retry leaked into the reply ("আগের উত্তরটি পৌঁছায়নি"): the retry note now forbids it.
- The first saved tree took one case's details ("floor 5"): trees and opening questions are now
  written in general words.
- Causes from the saved tree were added twice; an emergency message with a fault code got
  diagnosis questions after the emergency instructions; Chrome on Linux drew the project list in
  the wrong place.

---

## Version 2.0 (11 December 2026, evening): investigate before fixing
Client zip: `mad-ai-client_V2.zip`. Commits `c113cc1` … `e67ebba` (tag `v2.0`).
Why: the client's feedback that answers must reason like an engineer, ask questions and ask for
readings, not just repeat the manual.

### Changed (AI instructions, `app/prompts.py`)
- **Investigate first**: on a new problem the AI looks up the code, makes a ranked list of 2-4
  possible causes and asks the 2-3 questions or readings that best tell them apart (when and where
  it happens, subcode and fault log, indicator LEDs, a measurement with the exact points and meter
  range, a photo), each with why it matters.
- **Uses every answer**: says which causes became more or less likely, drops ruled-out ones, asks
  the next most useful check, never asks again for something already answered.
- **When a check or fix did not help**: never repeats it; says what the result rules out; checks
  that a surprising result was done the intended way; moves on, following the signal or power path
  from where it is known to be good to where it is lost.
- **Fix only when the evidence points to one cause** (or a quick, safe check that fixes at the same
  time), then how to confirm it worked; if nothing fits after several rounds, says so honestly.
- **Two reply shapes** (about 150 words, was about 80): while investigating, "এ পর্যন্ত" (confirmed
  and ruled out), the meaning of the code, "সম্ভাব্য কারণ" and "এখন যা জানা দরকার"; when the cause
  is found, "কারণ" with its evidence, "সমাধান" steps and how to confirm.
- **No manual page references in normal answers** (client's request): the AI uses the manual
  silently and gives the page only when the technician asks where something is written.
- Safety: never suggest moving or tapping wires while powered to watch an indicator; use a
  continuity check with power off and locked out instead.
- Thinking effort for diagnosis raised from medium to **high** (`DIAGNOSIS_EFFORT`), about 0.05
  US cents more per answer for clearly better multi-step reasoning.
- Test runner length limit raised from 120 to 200 words for the longer investigating answers.

---

## Version 1.0 (11 December 2026): first complete prototype
Client zip: the first client zip (before `mad-ai-client_V2.zip`). Commits `a610ab8` … `f98a919`
(tag `v1.0`).

### Added
- **Phone web app** (plain HTML / JavaScript, Bangla first): pick the equipment (only one is
  picked automatically), type the site, start a case; chat; red **⚠ জরুরি** emergency button with
  fixed emergency steps that work without the AI; safety notice on the start screen.
- **Diagnosis chat with the Anthropic API** (Haiku 5.5, thinking effort medium): Bangla answers with
  technical terms in English; the AI looks things up in the Smile3000 manual with two tools
  (`search_manual`, `read_pages`) instead of getting the whole manual; evidence labels Fact /
  Technician report / Hypothesis (High / Moderate / Low) / Unknown; general knowledge marked
  (সাধারণ জ্ঞান); safety rules (emergency first, no bypass, no live work, lockout inside the step,
  inspection mode); reply shape of about 80 words: meaning, 1-2 causes, up to 3 steps, one question.
- **Manual page references** after each step; tapping one shows the real page (the Bangla
  translation first, English one tap away) with the matching lines highlighted; only pages the AI
  really read count, others are marked "যাচাই হয়নি".
- **Topic check** before each message: off-topic questions (religion, politics, ...) get a fixed
  Bangla reply and never reach the diagnosis AI.
- **Photos**: camera and gallery buttons, up to 4 per message, shrunk on the phone; shown in the
  chat again when a case is reopened.
- **Voice**: 🎤 Bangla speech to text (Chrome on Android, free), keeps listening through short
  pauses; 🔊 read-aloud with the phone's Bangla voice; 🎤 hidden on iPhone (no Bangla there).
- **Finish case**: a Bangla summary by Haiku, then feedback (solved yes / partly / no, real cause,
  comments).
- **👍 / 👎 under every answer**, 👎 asking what was wrong and the right answer (with 🎤); rated
  answers exported as new test cases.
- **Admin page** (`/admin?code=...`): cases with feedback, CSV download, "Export data" zip.
- **Access code** for technicians; **test mode** (`MOCK_AI=1`) with fake answers at no cost.
- **Test runner** (`scripts/run_tests.py`) with 28 test cases (faults, safety, learning,
  off-topic); test-case collection form for the client.
- **Windows demo** (`START_DEMO.bat`): installs Python if missing, starts the app and a free secure
  link with a QR code page; **client zip** (`scripts/make_client_zip.py`) with a ready `.env` and
  the Bangla guide on top.
- Manual preparation scripts (text per page, page pictures) and the Smile3000 manual (English and
  Bangla translation).
