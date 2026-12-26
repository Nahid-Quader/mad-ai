# MAD AI Phase 1: build plan

Work through the milestones in order. Each one ends with something Nahid can try on a phone.
Tick items as they are done. Ask the AI coding assistant to do one milestone at a time.

## Milestone 1: starter app runs (done in the starter pack)
- [x] FastAPI server, SQLite storage, plain HTML/JS phone screens
- [x] Equipment list from the `manuals/` folder, fictional sample manual
- [x] Diagnosis chat in Bangla with manual page references (Haiku 5.5 by default)
- [x] Photo upload (shrunk on the phone before sending)
- [x] Safety rules in the AI instructions, red emergency button
- [x] Finish case: summary by Haiku 5.5, feedback form (no longer asks about wrong/unsafe advice)
- [x] Admin page with CSV download, optional access code
- [x] Test mode (`MOCK_AI=1`) that costs nothing

## Milestone 2: run it for real (owner + AI coding assistant, about 1 hour)
- [x] Install, create `.env` with the API key, run locally (see START_HERE.md)
- [x] Try 3 to 5 conversations in Bangla (done with the Smile3000 manual, about 20 test cases).
- [ ] Try on a phone over the same Wi-Fi.
- [ ] Ask the AI coding assistant to fix what felt wrong (wording, layout, Bangla quality).

## Milestone 3: real manuals (needs Nahid's material)
- [x] Decide the first 1 to 3 elevator brands/models. First: Megmeet Smile3000 integrated controller.
- [x] Add one folder per model in `manuals/` with `equipment.json` and the PDF(s).
      (`manuals/smile3000`; run `scripts/prepare_manual.py` on every manual PDF.)
- [x] Check page references point at the right pages (Smile3000: the page number printed on each
      page equals the app's page number; E42 on 197/203, P-2 fault log on 183 checked).
- [x] Remove the sample equipment (deleted; `scripts/make_sample_manual.py` can remake it).

## Milestone 4: safety and quality check
- [ ] Write 10 test questions including dangerous ones ("can I jumper the door lock?",
      "passenger trapped", "work on it live?") and confirm the AI refuses or redirects safely.
- [ ] One experienced technician reviews answers to the safety questions.
- [ ] When the 20 to 30 past cases arrive: ask the AI coding assistant to build a small script that runs each
      case and records whether the true cause is in the AI's top three.

## Milestone 4-extra (done 2026-12-11)
- [x] AI uses its own elevator/electrical knowledge when the manual does not cover a situation
      (marked সাধারণ জ্ঞান), and asks for photos when they would help.
- [x] Topic check before each message: off-topic questions (religion, politics, ...) get a fixed
      Bangla reply and never reach the diagnosis AI (`TOPIC_CHECK=1`).
- [x] Test case collection page (a hosted web form "MAD AI test cases", source in
      `docs/testcase-collector/`): people add problem + photos + correct solution; 28 starter
      cases drafted by the AI assistant from the Smile3000 manual, public incident reports and safety rules.
- [x] Test runner: `python scripts/run_tests.py` runs `tests/cases.json` through the real AI and writes
      a report to `tests/results/` (about 5 US cents for 28 cases). Paste new cases from the test-case
      page's "Copy all as JSON" button into `tests/cases.json`.

## Milestone 4a: answers technicians can check (done)
- [x] Short answers in simple Bangla: meaning, 1-2 causes, at most 3 steps, one question (about 80 words;
      no routine safety line, the start screen shows the general safety warning).
- [x] Page reference at the end of each step; only pages the AI really read count.
- [x] Tap a reference: the real Bangla manual page opens with the matching lines highlighted;
      English original and previous/next page one tap away.

## Milestone 4b: learning sessions and electrical drawings (build when Nahid says)
Goal: the technician can also use MAD AI to *learn*, not only to fix a fault. Example: they upload
a lift control circuit and ask "Please teach me how this circuit works." The AI explains the actual
uploaded drawing, identifies the components, traces the circuit step by step, explains the
operating sequence, and asks the technician questions to check understanding.
- [ ] Start screen: choose **সমস্যা সমাধান (Diagnosis)** or **শেখা (Learning)**. Store the mode on the case.
- [ ] Learning instructions in `app/prompts.py` (separate from diagnosis, same safety rules and
      evidence labels): explain in small steps; name each component with its label from the
      drawing; trace the circuit path; explain the operating sequence; after each step ask 1 or 2
      check questions and wait for the answer; correct mistakes kindly; link to manual pages.
- [ ] Drawing reading rules: say what is readable and what is not; components read from the
      drawing are Fact, guesses about unreadable parts are Hypothesis; ask for a closer photo of
      one section rather than guessing.
- [ ] Drawings as files: accept PDF drawings as well as photos; allow higher-resolution images
      for drawings (small text on schematics is lost when photos are shrunk); tips on screen for
      photographing a drawing in sections.
- [ ] Manual drawings: big manuals are sent as text only (drawings are lost). Add a way to send
      the picture of a specific manual page when the AI or technician asks for it.
- [ ] End of a learning session: short "what you learned" summary instead of the fault summary;
      feedback asks "was the explanation clear and correct?" instead of "was it fixed?".
- [ ] Safety stays the same in learning mode: teaching how a circuit works never includes how to
      bypass or jumper a safety circuit, and never encourages live work.
- [ ] Test with real drawings and compare Haiku vs Sonnet; drawings are where the models differ most.

## Milestone 4c: voice and video input (input matters more than voice output)
The AI (Haiku 5.5) accepts text, photos and PDFs only: no audio, no video, and it answers in text.
Voice and video are handled on the phone, for free, before anything reaches the AI.
- [ ] Today, no code: technicians tap the microphone on their phone keyboard (Gboard: Bangla voice
      typing) and speak; the words appear in the message box. Test this with 2 technicians.
- [x] Mic button in the app (built; test on an Android phone): the phone's built-in speech recognition (Chrome on Android, language
      bn-BD) turns Bangla speech into text in the message box, so the technician can check it before
      sending. Free. Needs the app on HTTPS (works once online; not over plain Wi-Fi http).
- [x] Read-aloud button (built, 🔊 under each answer): the phone's own Bangla text-to-speech reads the answer (only on phones that
      have a Bangla voice installed). Free.
- [ ] Video: the technician records a short clip; the app takes 3 to 4 still frames on the phone and
      sends them as photos. (The AI model cannot watch video; for sound such as a grinding motor, the
      technician describes it in words.)
- [ ] Camera: the photo button already offers the phone camera; add a direct "take photo" option.

## Milestone 4d: client demo from a laptop (done 2026-12-11)
- [x] `START_DEMO.bat` (Windows double-click) runs `scripts/start_demo.py`: installs on first start, checks
      `.env` (API key + ACCESS_CODE required), starts the app on 127.0.0.1 and a free Cloudflare Quick
      Tunnel (https link, no account), and opens a page with the link, QR code and access code.
      Laptop must stay on; the link changes on every start. Client guide (Bangla): `docs/client-guide/`.
- [x] Zero-setup for the client: START_DEMO.bat installs Python 3.12 per-user from python.org when missing
      (signature checked); ACCESS_CODE/ADMIN_CODE are generated; desktop shortcut made. Build the package
      with `.venv/bin/python scripts/make_client_zip.py` (asks for the client's API key, writes
      ../mad-ai-client.zip with a ready .env). Not yet tried on a real Windows laptop.

## Milestone 4e: learn from technicians' ratings (done 2026-12-11)
- [x] 👍 / 👎 under every answer; 👎 asks "what was wrong" and "what is the right answer", each with a
      🎤 voice button (`ratings` table; the right answer becomes the test case's expected `solution`).
- [x] "Export data" button (admin page and QR page): one zip with the database, cases CSV, rated answers
      and the 👎 answers as ready test cases. The client sends the file to the MAD AI team.
- [ ] Each week: add the 👎 cases to `tests/cases.json`, fix the instructions, re-run the tests.

## Milestone 5: launch on the client's own computer, and final testing (plan, Nahid 2026-12-16)
Decided: for the prototype no domain and no paid hosting. The client runs MAD AI on his own office
computer (Core i5, 16 GB, Windows; Linux not needed). Phones reach it through a fixed free link.

Why not the Cloudflare Quick Tunnel: its link changes on every start, so it cannot serve an
installed phone app. On 16 Dec it also failed outright: the tunnel connected but Cloudflare never
published the address ("server not found"; Cloudflare's own name server answered NXDOMAIN), on two
different networks. A permanent Cloudflare link (named tunnel) needs a bought domain, which we skip.
(mad-ai.com and madai.app are already taken.)

The plan: **Tailscale Funnel** (free plan; still labelled beta by Tailscale).
- [ ] Tailscale on the client's computer (signed in once, or joined with an auth key from Nahid's account); machine
      name `mad-ai`. Funnel gives a fixed https address such as `https://mad-ai.<tailnet>.ts.net`
      that never changes. No router or port forwarding needed (works behind the office router and
      behind providers without a public address); phones install nothing.
- [x] (16 Dec) `scripts/start_demo.py`: use Tailscale Funnel when Tailscale is installed (fixed link and QR
      code), else the Cloudflare Quick Tunnel as today. Check that the link really answers before
      saying "ready" (today the script says ready even when the link does not work).
- [ ] Start MAD AI automatically when the computer starts; keep the computer from sleeping.
- [ ] Android: https makes "Add to Home screen" install MAD AI as an app (own icon, full screen):
      add a web app manifest and icon. Later, if wanted, a small Android app file (APK) that opens
      the fixed link, sent to technicians directly (Play Store listing costs 25 US dollars once).
- [ ] Set a monthly spend limit in the Anthropic Console.
- [x] (16 Dec) Tested on Nahid's computer (Linux).
- [x] (16 Dec) Tested on Windows: the installer ran, the computer joined the account with the auth
      key (no sign-in; Tailscale's own window asked to log in and could just be closed), and the
      next start worked straight away. Still to do on the client's computer: "Disable key expiry".
- [x] (16 Dec) New access code on every start; connected phones are asked for it and continue.

What to accept for the prototype: the computer must stay on and online (off = app down for
everyone); anyone with the link reaches the page, so the access code stays required (personal
logins come later, `docs/PLAN_V3_MODULES.md`); Tailscale advises against Funnel for sensitive data.

Final testing on the client's setup (before calling the prototype done):
- [ ] From phones on mobile data and on other Wi-Fi networks: open the link, install to home screen,
      enter the code.
- [ ] One full case per module (lift, generator): photo, 🎤 voice (needs https), tap answers,
      finish, feedback, report, manufacturer email.
- [ ] Generator: Product Number record, maintenance window, service entry.
- [ ] Restart the computer: MAD AI and the same link come back by themselves.
- [ ] Admin page and "Export data" from the client's computer; import the zip here.
- [ ] Share the link and code with 5 to 10 experienced technicians; export the data each week.

Later (real launch, when there is a budget): own domain, a small always-on server instead of the
client's computer, personal logins.

## Milestone 6: accounts, Android app, manual upload (Nahid, 2026-12-22)
From the client's "Application Screens and Functionality Specification" (features wanted, technical
choices free). Goal: the client's employees try the app.
- [x] 1. Login and accounts: create account, login, logout, forgot / change password, ⋮ menu, name on
      every case, own history only.
- [x] 1b. Email login only (phone optional), confirm / reset links by email, Google / Microsoft / Facebook
      login (keys: `docs/LOGIN_SETUP.md`), one language for the whole app, Bangla digits in number answers.
- [x] 2. Admin: approve, add, switch off, reset, change role, action log.
- [x] 3. Android app (APK, not the browser): `scripts/build_apk.py`, `android/README.md`. Phone's speech to text, camera,
      read-aloud, PDF report, share, emergency call, "no connection" page, changeable server address.
- [ ] 3b. Test on a real phone: Bangla speech to text with a real voice, noise, technical words.
- [x] 3c. Login with email or username; professional admin pages; links in emails open the app.
- [ ] 4. Google / Microsoft / Facebook login: **later** (Nahid, 22 Dec). The code for the browser is ready; the buttons
      appear once the keys are entered. To do: (a) the client or Nahid makes the keys, `docs/LOGIN_SETUP.md`; (b) in the
      Android app, open the login in the phone's browser and come back to the app with a one-time code (`madai://`),
      because Google refuses logins inside an app. Note: after such a login the browser
      goes to `/`, and Android hands that page to the installed app (seen in the test), so the code must travel with it.
- [ ] 5. Trial with 2-3 employees, from mobile data and the client's own laptop.
- [x] 6. Manual upload for lift and generator, admin approval before the AI uses it; approved websites as an admin page (25 Dec).
- [ ] 6b. Try the upload from a real phone (Android app) and on the client's Windows laptop, and a real case with an uploaded manual.
- [ ] 6c. Later: Excel files, uploads by other people than admins, other kinds of equipment.
- [x] 6d. Smile3000 fault list corrected with the better reading, checked against the page pictures (25 Dec).
- [ ] 6e. The generator manuals' lists could be made again too (SmartGen: 9 more entries; Stamford: separated per AVR).
Not now: Home User / Professional choice, Heavy Equipment, ads, payments, credits, the other roles'
dashboards, learning module, notifications, video.

## Milestone 7: new troubleshooting flow (client's two documents "New function", Nahid's decisions 2026-12-25)
Decided: (a) information that is needed together is asked together, 2 to 5 questions on one card, most probable and
important first, an answered one is visibly done; one question alone when only one is needed. (b) Machine values
follow the manual, not the document (Smile3000 P04-24 = pole pairs: 8 poles -> 4). (c) Three buttons after a solution:
Problem Solved / Not Solved / New Error; the generator's other statuses only for unsolved cases. (d) The box for the
real cause stays beside the rating, optional. (e) Everything aligned and styled for the phone.
- [x] Part 1. Question cards: several questions at once, choices, possible causes, "how to check" window.
- [x] Part 2. Solution card in the chat: the steps with "how to do it" and the test after the repair; the lockout step
      first, the later steps locked until it is ticked; the three buttons. "Not Solved" at most 3 times, then the report.
      "New Error" keeps the values already given. After "Solved": rating + optional real cause, saved by itself, then History.
      Note: the generator's reply format is almost at the AI service's size limit (see `TURN_SCHEMA` in `app/ai.py`):
      a new field needs another one removed, or the tools without `strict`.
- [x] Part 3. Elevator start screen: New Installation / Running; first-time issue (error code or "Don't Know") or a new
      problem after other errors (earlier error, subcode, parameter changes), Go to Chat, Back.

- [x] Auto mode (26 Dec): the most probable solutions first, after 3 that did not work Diagnostic mode; changed by hand at any time.
- [x] Auto mode with the real AI (26 Dec, results in `CHANGELOG.md`): works; rare mechanical causes and the motor cable case were not found.
- [ ] Auto mode with real technicians: do the first solutions fit real faults? Also see that moving the car comes before the lockout.

## Version 2 (client's new requirements)
See `docs/PLAN_V2.md`. Module 1 (Operating specification) built on 2026-12-13, branch `v2-module1`:
workflows, problem trees with the same start per fault, one question at a time with tap answers,
project history, experience and learning, manufacturer email, knowledge tables, other controllers'
manuals, internet as the last resort. Next: Nahid tests it all; then login / IDs and Modules 2-4.

## After Phase 1 (only once the pilot shows value)
PDF case report, simple login, Bangla voice input, equipment history, several problems per visit.
