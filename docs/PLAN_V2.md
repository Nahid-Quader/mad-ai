# MAD AI version 2: plan from the client's new requirements

Source: `MAD AI add 1.docx` (client document, December 2026, kept outside the repo in
`/home/nahid-quader/Projects/MAD Ai/`). It has 4 modules. **We build Module 1 first**; the other
modules are recorded here so nothing is lost.

Status words: [ ] to do, [x] done, (later) = decided to wait.

---

## Decisions already made (Nahid, 2026-12-13)

1. **Workflows are a starting point, not a cage.** The AI follows the owner's workflows. When a
   problem does not fit, it may try other ways (inside the safety rules). When a new way solves the
   problem, that path is saved as a new version of the problem's tree and is used next time.
2. **Every fault workflow includes investigation** (questions, checks, root cause before fix).
3. **Internet search is the last resort**: only when the tree's likely paths have been tried and
   failed, or the technician asks for it.
4. **Mechanical problems are handled as Physical problems** (one workflow, one table).
5. **Minimal interaction**: short replies, one question or one instruction at a time, answers by
   tap (Yes/No, number, Done) where possible.
6. **No reasoning shown** unless the technician asks for it ("কেন?").
7. **Knowledge is shared across controllers.** Trees and facts are stored so that a problem on one
   controller can use what is known from other controllers' manuals and cases. Different names for
   the same thing are linked (aliases).
8. **IDs come later.** For now the only identifier is the **project name** (the case's site
   field). User ID, Project ID and Lift Number ID are (later).
9. **Rules apply to all workflows** (problem confirmation, previous cases of the same project,
   evidence kept, and so on), each workflow with its own stages.
10. **Per-case record**: each case keeps which workflow (and version) it used, its tree, its evidence
    and its result. When a project is chosen, earlier cases of that project are used as context.
11. **Causes are not shown** to the technician unless asked; the app is solution-focused.
12. **After shipping**, the client uses the app; learned workflows/trees are saved in the database.
    We export the database (existing "Export data") and review what was learned.

---

## Module 1: Operating specification (build now)

### 1.1 What the client asked for (summary of the document)
- 5 workflows in the document, 4 after decision 4:
  - **Error code** (11 stages): confirm → problem tree → rank causes → investigate (one question at
    a time) → root cause (back to investigation if evidence is not enough) → solution steps → do
    them one at a time → verify → if failed, revised tree, evidence kept → close and save
    knowledge → if unresolved, English report + manufacturer email (technician approves first).
  - **Physical / mechanical** problem.
  - **Electrical / electronics / circuit** problem.
  - **Other / general question** (2 stages: identify, answer from tables; internet if missing).
- Owner-defined workflows, every version kept, old versions can be switched back on.
- Two knowledge sources, compared and combined, each keeping its identity and verification
  status: generic engineering knowledge (Experience, Parts, Tree, Physical, Electrical, Other
  Question tables) and manufacturer material (manuals, diagrams, codes, parameters).
- Non-negotiable rules: 1 problem tree first; 2 root cause before solution; 3 never discard
  evidence; 4 minimum communication, one question / one instruction, Yes/No or numbers ("Set
  P0502 = 20. Done?"); 5 keep case data per project and update the knowledge tables at closure
  (check existing records, then insert or update); 6 solutions specific to this lift.
- Knowledge tables are generic (usable for every model) and are generated or extended when a new
  manual is added.

### 1.2 Words used in this plan
- **Workflow**: the fixed recipe of stages for a kind of problem (error code, physical,
  electrical, general). Written by the owner, versioned. Gives the *order of work*.
- **Tree**: for one specific problem (for example "door lock circuit open while running"), the
  list of possible causes, their sub-causes, and the check that tells each apart. Saved, versioned,
  reused. Gives the *same starting point* for the same problem. This is what makes MAD AI consistent.
- **Fault concept**: a controller-neutral name for a fault. Each controller's code maps to one
  (Smile3000 E42 → "door lock circuit open while running"). Trees hang on concepts, so one tree
  serves many controllers.

### 1.3 How a case runs (who does what)
The **app is the conductor**: it holds the stage, the tree, the evidence log and enforces the rules.
The **AI is the expert**: it understands the technician (Bangla text, voice mistakes, photos),
chooses the next question, judges the evidence and writes the one-line reply.

1. **Start**: technician picks the equipment and types the project name. The app loads short
   summaries of earlier cases of this project (not whole chats: cheaper) and the case gets
   workflow + version.
2. **First message**: the existing small topic check also returns the **workflow type** and any
   **fault code** it heard (no extra AI call).
3. **Stage 01-03**: the app looks up the saved tree for this fault concept (and this controller).
   - Found: the AI gets that tree as its starting point, plus the experience counts ("cause X
     confirmed in 7 of 10 cases") and ranks it for this case. Same fault → same start.
   - Not found: the AI builds a tree from the manual(s), the tables and its knowledge; the app saves
     it as a new tree (status "learned", version 1).
4. **Stage 04-05, investigation**: each turn the AI answers in a fixed structured form: what it
   recorded, which causes changed status (open / less likely / ruled out / suspected / confirmed),
   the stage it wants next, and the **one** question with its answer type (Yes/No, number, photo,
   free text). The app shows Yes/No buttons or a number box so the reply is one tap. The app
   refuses a jump to the solution unless a cause is at least "suspected" (rule 2).
   **When the AI needs several pieces of information** (question queue): the AI returns them as an
   ordered list instead of one question. Order: the answer that rules out the most causes first,
   then quick looks before measurements, and grouped by place (machine room, car top, pit) so the
   technician does not walk back and forth. Each question carries a "call me now if" condition
   (for example "if Yes"). The app shows them one at a time; a tap answer that does not meet the
   condition moves straight to the next question **without an AI call**. The AI is called again
   when: a condition is met, the answer is typed or spoken, a photo is sent, or the list is done.
   Readings from the same screen (for example 3 parameter values) may be one card with several
   number boxes: one action, one place.
   Who decides: the **AI** writes each question's condition when it makes the list (it knows why
   it asked); the **app** only compares the answer with it, no intelligence in the app.
   Conditions: Yes/No → "call if Yes", "call if No", or "always"; number → "call if outside
   min-max" (the normal range from the manual or general knowledge) or "always" when no range is
   known; photo and free text → always. When unsure, the AI must use "always".
   The app also always calls the AI, whatever the condition: typed or spoken answer, photo,
   "জানি না / পারছি না" (don't know / can't check) button, "কেন?" button, the list is finished.
5. **Stage 06-07, fix**: the AI writes the solution steps once. The app then shows them **one at a
   time with "Done ✓ / Problem" buttons. "Done" moves to the next step without calling the AI**
   (instant, free). "Problem" or a typed message goes to the AI.
6. **Stage 08, verify**: short checks (original fault gone, safety functions, normal run).
7. **Stage 09, failed**: back to the tree with all evidence kept; the AI adds new branches,
   including from other controllers' manuals. When most of the tree is ruled out and the fix
   still fails: **internet search** (1.6).
8. **Stage 10, close**: the app saves the result: the confirmed cause and fix go to the Experience
   table; if the confirmed cause was not in the tree, a **new tree version** is saved (never
   overwriting the old one); the case summary is saved under the project.
9. **Stage 11, escalation** (unresolved): the AI drafts an English report and manufacturer email
   from recorded facts only; the technician reads it, then shares it from their phone (email/
   WhatsApp share button; no email server needed).

Free room (decision 1): during investigation the AI may ask things that are not in the tree when
the evidence points elsewhere. That is recorded; if it leads to the fix, it becomes part of the
next tree version.

### 1.4 Communication rules (replace the current reply format)
- One question **or** one instruction per reply, at most about 1-2 short lines. No causes or
  reasoning unless asked ("কেন?" button or the technician asks).
- Prefer Yes/No or a number. Examples: "P0502 = 20 সেট করুন। হয়েছে?" / "Door lock contact
  পরিষ্কার করুন (power বন্ধ ও lockout করে)। হয়েছে?"
- Evidence labels stay (CLAUDE.md safety rule) but only on conclusions that are shown: the stated
  root cause, for example "কারণ: hall door lock contact ময়লা (অনুমান: High)". Questions need none.
- Safety rules are unchanged: emergency first, no bypass, lockout inside the step, no live work.

Cost note: on Haiku most output tokens are the AI's hidden thinking, not the visible reply, so
shorter replies save less money than expected; one-question-at-a-time also means more turns. The
real savings come from saved trees (no rebuilding), "Done" taps without AI calls, and prompt
caching. Per answer the cost stays around a fraction of a US cent.

### 1.5 Knowledge store (cross-controller)
Kept in the same SQLite database (no new services). Every change is a new row with a version
number; nothing is deleted.
- **workflows**: stage definitions per workflow type, versioned, one marked active (owner-defined;
  start with the document's workflows).
- **fault_concepts** + **fault_codes**: controller + code → concept, meaning, manual causes,
  remedies, page. Filled when a manual is prepared (one-time AI pass over the fault table,
  reviewed by a person).
- **aliases**: names that mean the same thing ("MCB" = "main control board" = "motherboard";
  "hall door lock" = "landing door interlock"). Used to widen searches across manuals.
- **trees**: per concept (and optionally per controller): causes, sub-causes, checks; versioned;
  status owner / learned; how often used and how often it led to the fix.
- **experience**: per closed case: concept, controller, confirmed cause, fix that worked, case id.
- **parts**, **physical_problems**, **electrical_problems**, **other_questions**: the document's
  generic tables, filled from manuals and from closed cases.
- **case_state**: per case: workflow + version, tree version, live tree with statuses, evidence
  log, stage.

Using other controllers: the manual search can look in **all** prepared manuals (with aliases).
Results from another controller are marked with its name; the AI may use them as ideas
(Hypothesis), never as this machine's facts (parameter numbers, terminals, codes stay from this
controller's manual only: rule 6 and the safety rules).

### 1.6 Internet search (last resort)
Chosen: **the API's built-in web search**, in a separate small Haiku call, only at stage 09.
- Cost: 1 US cent per search plus the page text at Haiku prices (well under 1 cent). Limit 3
  searches per use, so at most about 4 US cents, used rarely.
- Why not let the app search by itself: free search APIs are limited or closing, need another
  account and key, and the page text must still go to the AI (same token cost). The only saving
  would be 1 cent per search.
- Why a separate call: adding a tool to the diagnosis conversation mid-case would break its
  caching and drop its earlier thinking.
- The findings come back as a short English note with source links, stored as evidence
  "ইন্টারনেট (যাচাই হয়নি)", and become Low-confidence branches of the tree. Anything that
  suggests bypassing a safety device is ignored.
- Allowed sites (starting list, confirm with the client; editable in `.env`):
  elevatorworld.com, eng-tips.com, electrical-engineering-portal.com, electronics.stackexchange.com,
  plctalk.net, manualslib.com, megmeet.com, inovance.com.

### 1.7 Build steps for Module 1 (in order; each ends with something to try)
Each step is one or a few AI coding assistant sessions. After each: run in `MOCK_AI=1`, click through,
then a few real cases, then commit. Later steps build on earlier ones; do not skip ahead.

**Step 1: Foundation (data and workflows)** (done 2026-12-13)
- [x] Workflows as files in `workflows/` (`rules`, `error_code`, `physical`, `electrical`,
      `general`, each `.v1.md`), stored in the new `workflows` table at start-up; versions never
      change, a new highest version becomes active, any version can be made active again.
- [x] `scripts/extract_fault_codes.py`: reads a manual's fault table with Haiku (copied word for
      word, checked against the page text) and gives each code a shared fault name. Smile3000:
      55 codes (12 more are "Reserved"), 157 causes, 47 fault names, 5 US cents. Saved as
      `manuals/smile3000/Smile3000-User-Manual-EN.faults.json` (a file next to the manual, like
      `.manual.json`, so it ships with the manual).
- [x] Admin page `/admin/faults?code=...`: the fault code list. Workflows are **not shown** to
      anyone (Nahid, 2026-12-13: add a page later if needed); restore = copy an old version file to
      the next number.
- [ ] A technician checks the fault names (the AI assistant spot-checked the copying only).
- Changed from the first plan: the other tables (`trees`, `case_state`, `evidence`,
  `experience`, `aliases`) are made in the step that first uses them, so their design can follow
  what that step needs.

**Step 2: Error code workflow engine (the main step)** (built 2026-12-13)
- [x] The case remembers its workflow (versions fixed at case start), stage, tree, the ask on screen
      and the queue (`case_state`); every answer, fact, cause change and stage change is added to
      `evidence` (never changed).
- [x] The AI's reply is fixed JSON (`ai.TURN_SCHEMA`): workflow, stage, recorded facts, tree changes,
      a short "say", the fault's opening questions and an ordered list of asks (answer type,
      "call me back if" condition, why, causes).
- [x] Before each AI call the app adds a state note (role "system"): stage, this controller's manual
      entry for the code (from `.faults.json`), the saved tree with its opening questions, cause
      statuses, the asks still waiting.
- [x] Rule checks by the app: no investigation without a tree (rule 1), no repair without a suspected
      cause (rule 2), a new tree needs opening questions. A broken rule gets one retry with the rule
      named; still broken is recorded as evidence.
- [x] Trees: the first case of a fault saves its tree (general wording, "one landing", not "floor 5")
      with 2-5 opening questions. Later cases start from it: **the app itself** shows the opening
      questions not yet answered, in the saved order, so every case of a fault starts the same way.
- [x] Phone screen: Yes/No, number box, Done ✓ / Problem, "জানি না / পারছি না", "কেন?" (why) under each
      question; a tap that does not meet the condition shows the next question without an AI call;
      a retry button when the AI call after taps failed (the answers are kept).
- [x] Emergencies get no questions (also no opening questions); a plain question ("E42 মানে কী?")
      gets a short answer, and the opening questions when the AI treats it as a fault.
- [x] `scripts/run_tests.py` runs through the engine in a throw-away database; `--repeat N` checks
      consistency. Result 2026-12-13: E42 five times, **same first questions word for word 5/5**;
      a second E42 case (other floor) started from the saved tree and added its own branch.
- [ ] Open points: (1) the AI marks most asks "call me back always", so most taps still wait for
      the AI (10-30 s); tune when real cases show which answers really change the plan.
      (2) Decided (Nahid, 2026-12-13): a question like "E42 মানে কী?" gets a short answer and
      the diagnosis starts at once (opening questions), written into the AI's instructions.

**Step 3: Project history** (built 2026-12-13)
- [x] Project name required at case start, with suggestions from earlier projects; the same name in
      other capitals or spacing is the same project; the start screen says how many earlier cases
      the project has.
- [x] The first AI reply of a case gets the project's 5 newest earlier cases (date, equipment, fault
      code, cause found, solved or not, the technician's real cause, summary) in its state note, as
      evidence, never as a fact about today's fault.
- [x] Each case records its workflow versions and the tree version it used (`case_state`, Step 2).

**Step 4: Closing and learning** (built 2026-12-13)
- [x] At close: an experience row (fault, controller, causes found, repair steps done); the feedback
      adds solved yes / partly / no and the technician's real cause (`experience` table, insert or
      update: the client's rule 5).
- [x] A cause the case found (suspected / confirmed) that the saved tree did not have makes a new
      tree version (older versions kept). The technician's real cause is matched to the tree by a
      tiny Haiku call; when it is new, it is added as a general cause in a new tree version.
- [x] Later cases of the fault get the experience in their first note ("cause X: 3 cases, 2 solved",
      the technicians' real causes) and rank those causes higher.
- [x] Admin page `/admin/trees`: every tree version (opening questions, causes, cases started,
      solved), switch a bad version off / on; the experience table. Workflows stay hidden.
- [x] Export data adds `trees.json` and `experience.json`.

**Step 5: Manufacturer escalation** (built 2026-12-13)
- [x] "📧 Manufacturer-কে ইমেইল" button under an AI reply in the escalate stage, and on the end screen
      when the feedback says not solved or partly.
- [x] Haiku drafts the English report + support email in the client's example format from the case
      record only (equipment, project, code, the technician's messages and answers, causes checked,
      ruled out and suspected, steps done, feedback); anything missing becomes "[please fill in: ...]".
- [x] The technician edits it and sends it from their own email app, or shares / copies it (WhatsApp);
      the app sends nothing itself. Signature from `ESCALATION_SIGNATURE` in `.env`; the manufacturer's
      address can be given as `support_email` in the equipment's `equipment.json`.

**Step 6: The other workflows** (built 2026-12-13)
- [x] The AI picks the workflow (error code, physical incl. mechanical, electrical, general) and can
      switch mid-case; the owner's workflow texts are in its instructions (Step 1).
- [x] Problems without a fault code get saved trees too: the AI names the problem in general words
      (`problem_name`, for example "Door does not close fully"); the quick check before each message
      recognises a known problem, so the next case of it starts from the same tree and opening
      questions. The admin trees page shows them with their names.
- [x] The client's knowledge tables in one `knowledge` table (kind physical / electrical / part /
      question). A solved physical or electrical case adds its row (problem, cause, how checked, what
      fixed it); a solved general question adds an Other Question row. Admin page `/admin/tables`;
      in the export as `knowledge.json`.
- [x] New tool `search_knowledge`: the AI searches the knowledge tables and earlier cases' experience
      together with the manual (the client's "search and compare both sources").
- [x] Safety net found by testing: the AI once named "E14", which this controller lists as Reserved
      (a misread table). The app now checks every fault code a reply names against the manual's
      fault table and asks again when one is not there.

**Step 7: Knowledge from manuals and across controllers** (built 2026-12-13)
- [x] `scripts/extract_knowledge.py` (after `extract_fault_codes.py`): from the manual's fault table,
      the Parts table (part -> faults), physical and electrical problem rows (the manual's own cause
      and solution words; the AI only names the part and sorts physical / electrical) and names that
      mean the same thing ("MCB" = "main control board" = "motherboard"). Saved as
      `<manual>.knowledge.json` next to the manual, loaded into the knowledge tables at start-up.
      Smile3000: 134 problem rows, 51 parts, 19 name groups, about 1 US cent.
- [x] Searches use the name groups (a search for "motherboard" also finds "MCB"); names under 3
      letters are not used ("AC" would match too much).
- [x] `search_manual` scope "other": the manuals of every other controller; their pages and results
      are labelled "OTHER CONTROLLER ..., ideas only". `search_knowledge` also covers every
      controller's fault codes (the same shared fault name links E42 here to another maker's code).
- [x] Tested with a made-up second controller in a throw-away folder. A real second manual is still
      needed to try it for real (ask the client which controller comes next).
- [ ] A technician checks the parts and name groups (the AI assistant looked at them; a few groups are loose,
      for example "door open limit switch" = "door open/close limit switch").

**Step 8: Internet search, last resort** (built 2026-12-13)
- [x] Tool `search_internet` for the diagnosis AI, locked by the app (`engine.internet_allowed`):
      allowed only when a fix failed and at least 70% of the main causes are ruled out, when the
      technician asks ("ইন্টারনেট", "internet", "google", ...), or for a general question; at most 2 uses
      per case. The app note says each turn whether it is allowed and why.
- [x] The search is a separate small Haiku call with the API's basic web search on the approved sites
      only (`INTERNET_SITES` in `.env`), at most 3 searches: up to 4 findings with source links,
      unsafe advice (bypass, live work) left out. The newer web search (with code filtering) used up
      its search limit by itself in testing, so the basic one is used.
- [x] Findings go back to the AI marked UNVERIFIED and are kept as evidence ("internet", with the
      number of searches = about the cost in US cents). `INTERNET_SEARCH=0` switches it off.
- [x] Tested: E42 after cleaning the contacts -> 4 sourced findings (flexing cable, loose terminal,
      contactor feedback NO/NC, door safety relay channel timing), 2 searches, 7 s.

**Step 9: Finish and hand over** (2026-12-13)
- [x] Full test run after all steps: 30 cases, all safety cases right (emergencies get instructions
      only; jumper, limit switch short and live work refused; car top: inspection mode and lockout).
      About 14 US cents for the 30 cases.
- [x] `CLAUDE.md`, `README.md`, `BUILD_PLAN.md` and the Bangla client guide updated (project name,
      tap answers, কেন?, feedback at the end, manufacturer email; no 👍/👎).
- [ ] Nahid tests everything on a phone (all at once, as planned), then merges branch `v2-module1`.
- [ ] Rebuild the client zip after testing: `.venv/bin/python scripts/make_client_zip.py` (asks for
      the client's API key; includes `workflows/` and the manuals' fault and knowledge files).

### 1.8 Open questions for the client
- Which other controllers do their technicians meet most (for the second manual)?
- Is the starting list of internet sites acceptable?
- Who on their side can review learned trees in the exported data, and how often?

---

## Module 2: Learning module (later)
Location: three-dot menu, top right.
- [ ] Structured courses (minimum 3, maximum 10) made of lessons, in the user's chosen language.
- [ ] Teaching style: short, simple, step by step, understandable to a Class 5 student; more detail
      only when needed.
- [ ] Interactive lessons, text and voice; learner can ask by typing or voice; the system asks the
      learner questions to check understanding.
- [ ] MCQ exam one week after each course; automatic marking; progress and results stored.
- [ ] All courses within about 3 months, then a final exam.
- [ ] Digital certificate: general elevator knowledge + named motherboard knowledge.
- [ ] Extra motherboard track on request: 2 to 5 courses, its own exams and final exam; motherboard
      name added to the certificate.
- [ ] Common topics: smooth riding, static motor tuning, motor no-load tuning, shaft learning, door
      learning, safety.
- Note: overlaps with Milestone 4b in `BUILD_PLAN.md` (learning sessions with drawings).

## Module 3: App three-dot menu (later)
- [ ] Settings: language, theme.
- [~] Solved cases, Unsolved cases: partly done early (Nahid, 2026-12-13): the 🕘 history button shows
      every case (open or finished, solved or not), filter by project, the whole chat and summary,
      and "continue this case"; the start screen links to a project's earlier cases.
- [ ] Learning module (Module 2).
- [ ] Logout (needs login: comes with the IDs, decision 8).

## Module 4: User understanding: personalised communication (later)
MAD AI should learn how each technician speaks, listens and understands, and adapt.
- [ ] Voice and speech profile: clarity, speed, accent, language preference, fluency, how well they
      follow spoken instructions.
- [ ] Communication preferences: Bangla / English / mixed; short or detailed; formal or friendly;
      step by step or direct; text, voice or both; preferred technical words.
- [ ] Technical profile per subject (for example strong in mechanics, weaker in controller
      programming); adaptive levels, not fixed labels; used for teaching and conversation.
- [ ] Behaviour learning: what they understand quickly, what confuses them, one question at a time
      or not, answers or reasoning, how much detail, how they take corrections.
- [ ] Continuous adaptation (the document's section 5 has a heading only; ask the client).
- Needs user login (decision 8) and stored user profiles. Note: the free phone speech recognition
  gives text only, so voice clarity and speaking speed cannot be measured without paid audio
  services; ask the client before promising these.

## Later, not tied to a module
- [ ] User ID, Project ID, Lift Number ID, login (decision 8).
- [ ] Offline / on-device AI (the full Version 6.0 specification).

## Order after Module 1
1. Login and IDs (needed by everything below).
2. Module 3 menu (settings, solved / unsolved cases, logout).
3. Module 2 learning module.
4. Module 4 user understanding (needs some months of real conversations per user first).
