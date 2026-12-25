# MAD AI version 3 plan: modules (Generator first) and language choice

Sources: the client's "MAD AI generator module.docx" (generator spec, 31 parts, received
2026-12-14 evening) and "MAD AI heavy equipment.docx" (heavy-equipment spec, 31 parts, for a later
module), discussed with Nahid on 2026-12-14. The generator part of this plan is being finished. The lift work (version 2, `docs/PLAN_V2.md`) becomes the first module; Generator is the
second. More modules (heavy equipment, home appliances, ...) must be addable later without
changing code.

## Decisions (Nahid, 2026-12-14)
1. **No Mother AI / Child AI as an AI agent. Instead: a knowledge update script** (Nahid,
   2026-12-14). The specs' "Mother AI" (autonomous research, monthly updates, approval) becomes a
   script that keeps each module's knowledge up to date. The AI is used only as a reader:
   1. what to look for: the models in the equipment records, plus knowledge gaps noted in cases;
   2. find documents: a fixed list of manufacturer document pages (DSE, ComAp, SmartGen, Woodward,
      Cummins, Perkins, AVR makers, ...); free web search only where needed (paid per search);
   3. download PDFs (only public, permitted documents: no logins, paywalls or copy protection);
   4. PDF to text: `prepare_manual.py` (no AI); scanned manuals need free OCR software;
   5. pull out facts (fault codes, maintenance intervals, part numbers, test values): the AI, as in
      `extract_fault_codes.py` / `extract_knowledge.py` (a few US cents per manual);
   6. compare with what is stored (new edition, changed value, conflict): no AI;
   7. approve: a person, on an admin page list "needs review" (Verified / Needs review /
      Unverified / Rejected / Superseded). Nothing is used as a confirmed fact before approval.
   How it runs: we start with a one-time research run that gathers enough information for the
   common models (manuals rarely change, so no monthly cycle is needed). After that the script runs
   now and then, by hand, on Nahid's computer: for a new model, a knowledge gap, or a new edition.
   Later a "run update" button on the admin page once the app has hosting that allows long jobs.
   **Decided (Nahid, 2026-12-16): no self-updating for now.** It comes with user accounts: an
   admin starts the update from the admin screen, which first shows what it will search for (the
   models, gaps and documents) and the approximate cost of the searches and the extraction; the
   admin confirms, then approves the results. Fits the client's user-based requirements (roles).
   Learning from real cases (saved trees, experience, technicians' real causes) stays as for lifts;
   workflows change only by a new version file. There is no local (on-device) AI.
2. **Next module: Generator** ("MAD AI generator module.docx"). "MAD AI heavy equipment.docx" is
   for a later Heavy Equipment module. Both use the same method (identify, classify, tree, basic
   checks before instrument tests, cause before repair, check after repair), for every module.
3. **Manuals exist.** We search the internet once (as a research job, not an app feature, with
   sources from any country) for the manuals of the most common generators and controllers,
   starting with the ones used in Bangladesh, then prepare them with the scripts.
4. **Language option:** Bangla (default) or English. With English chosen, the AI answers in English.
5. **Project names will be fixed** (picked, not typed); plan as if they already are.
6. Everything about **user profiles and user management** is collected below, to be built when
   login comes.
7. **Global, not Bangladesh only.** MAD AI is for technicians in any country; the first release is
   in Bangladesh. Nothing in the app may assume Bangladesh: the server's country and emergency
   number are settings (`COUNTRY`, `EMERGENCY_NUMBER`, default Bangladesh / 999; done 2026-12-14).
   Every internet search uses sources from any country: the app's last-resort search, and our own
   research for manuals and parts. "Most common in Bangladesh" only decides which manuals we
   prepare first. Workflows and safety rules must not assume one country's mains supply, standards
   or phone numbers. **Later the country comes from the user** (Nahid, 2026-12-14): the user's
   country decides the emergency number, mains supply, standards and the default language. The
   server settings then become only the default for users without a country.

## Generator diagnosis: what is built (in order; each step ends with something to try)
Order decided by Nahid (2026-12-14): generator diagnosis first; preventive maintenance and VFD are
the next plans. References "Part N" are to "MAD AI generator module.docx".

### G1. Module layer (lifts = module 1, generator = module 2) — done 2026-12-14
- `modules/<id>/` per module: a settings file (names in Bangla and English, the AI's expert role,
  scope, topic filter text, off-topic reply, emergency screen text, internet sites), its own
  `workflows/`, `manuals/` and knowledge files.
- Start screen: **Elevator / Generator** (Part 3.1; VFD added when its plan is built).
- `cases.module`; trees, experience and knowledge are kept per module, so generator knowledge never
  changes lift knowledge (Parts 25.3, 29.16).
- The fixed AI instructions and the answer format (workflow names) are built per module; still the
  same text for every request of a module, so caching keeps working.
- Try: lifts work exactly as before; a generator case opens with its own module.

### G2. Project, Product Number and the generator record — done 2026-12-14
- After Generator: pick **Project → Generator Product Number** (Part 3.2), or add a new Product
  Number. Every case, photo and report belongs to one Product Number (optional since 22 Dec, Nahid).
- **Generator record** per Product Number (Part 4), every field optional: brand, model, serial, fuel
  type (Petrol / Diesel / NG / HFO / Dual fuel), application, running hours; engine (brand, model,
  serial, mechanical / electronic, fuel system, fuel pump and injector models); alternator (kVA,
  kWe, voltage, frequency, phases, excitation type, AVR model); controller (maker, model, firmware);
  power ratings (prime / standby kVA and kWe kept apart). Filled on a form, and by the AI: what the
  technician says during a case is offered to the record ("technician report") so it is not asked
  again (Part 23 stage 3: ask only for missing details that are needed).
- The first note of a case gives the AI the record and **this generator's earlier cases** (like
  the project history today).
- Manuals belong to component models (engine, controller, AVR), not to one generator: the record
  links to the manuals of its components; `search_manual` searches those, "other" searches the
  rest of the module (ideas only).
- Try: two generators in one project, each with its own record and history.

### G3. Language choice (Bangla / English) — done 2026-12-14
- See "Language option" below. The spec asks for both (Part 22.1). Built for both modules.

### G4. Generator workflows (`modules/generator/workflows/*.v1.md`) — first version done 2026-12-14
(workflows, instructions and the PASS / FAIL test answers; the six cause statuses are mapped onto
the existing ones: open, suspected, confirmed, less likely, ruled out)
- **rules**: test before repair (Part 14), identify the fuel technology before any check (2.1),
  basic test with ordinary tools first, expert test only when needed and only if the technician has
  the instrument (6.2), the technician's own diagnosis is a clue not the answer (22.2), check sensor
  readings against reality before blaming the sensor (9.3), never invent values, passwords,
  calibration or programming steps (12), kVA is not kWe (4.5), ask for a specific document only
  when needed (18.1), communication (22), safety (21).
- **Main workflow = the spec's master workflow (Part 23)**: identify → safety screening → search
  knowledge and manuals → internet only if a model fact is missing → ask for a specific document
  only if still missing → problem tree → prune with evidence → test components → root cause →
  repair → **check after repair** → close and report.
- **Workflows per kind of problem** (the AI chooses, as for lifts; the 9 categories of Part 5 map
  onto them):
  - `error_code`: a controller alarm or ECM/ECU fault code;
  - `engine`: engine, fuel (per technology), air, cooling, lubrication, starting and charging
    (categories 01, 08);
  - `electrical`: alternator, AVR, excitation, voltage / frequency, harmonics, breakers and
    distribution, ATS / AMF (categories 02, 06, 07);
  - `control`: generator controller, ECM/ECU, sensors and inputs, communication, operation and load,
    synchronisation and load sharing (categories 03, 04, 05);
  - `general`: questions that are not a fault (installation, commissioning, servicing; category 09).
- **Test results** as tap answers: PASS / FAIL / INCONCLUSIVE / NOT TESTED / NOT APPLICABLE (14.1).
- **Cause statuses** (13.5) mapped onto the tree: Suspected, Under investigation, Supported by
  evidence, Confirmed, Eliminated, Unable to verify.
- Natural gas and HFO get their own branches (Part 11): no open flame for gas leaks; HFO heating,
  viscosity and hot fuel; no universal HFO temperature or viscosity.
- Try: "engine cranks but does not start" on a diesel builds the tree of Part 8.1 and asks one
  question at a time.

### G5. Generator safety, emergency screen and topic filter — done 2026-12-14
- Emergency (Part 21): fire, fuel or gas leak with fire risk, gas smell, carbon monoxide symptoms,
  electric shock, injury → stop, shut down and isolate if safe, ventilate, call the emergency
  number. Red button with generator text; keeps working without the AI.
- Stop-work conditions (21.6) and the hard rules: never loosen high-pressure injector pipes while
  cranking or running; never bypass filters, protections or interlocks; mains isolation and backfeed
  prevention before electrical work; beware of automatic starting (lockout of the controller and
  battery); lockout / verify zero voltage.
- Topic filter and off-topic reply for generators (engines, alternators, controllers, ATS,
  breakers, electrical work, safety).
- Try: "gas smell near the generator" gives the emergency answer, no diagnosis.

### G6. Generic component knowledge (Database A, Parts 6, 7, 16) — done 2026-12-14
- The AI drafts one record per component of Part 7 (about 200: fuel, petrol, gas, HFO, air,
  cooling, lubrication, mechanical, starting, sensors, alternator and excitation, control and
  distribution): function, working principle, common failures, symptoms, **basic test** (ordinary
  tools), **expert test** (instruments), required tools, expected result, interpretation, safety.
  General knowledge only: no model-specific values (those come from manuals).
- Every record starts as **Needs review**; the client reviews them on an admin page list; the
  diagnosis AI finds them with `search_knowledge` and labels them (সাধারণ জ্ঞান).
- One-time cost: a few US dollars.
- Try: "how do I check the hand primer?" answers from the record, step by step.

### G7. Manuals: first research run and the knowledge update script — code done 2026-12-14
(part manuals matched to the record, generator fault extraction, `docs/GENERATOR_MANUALS.md`,
`scripts/update_knowledge.py` with `modules/generator/sources.json`; the DSE / ComAp manuals need a
free account: Nahid downloads them by hand; an admin "run update" button needs hosting that allows
long jobs)
- First research run (worldwide sources, Bangladesh's most common models first): controller manuals
  (DSE, ComAp, SmartGen, Woodward: alarm lists, inputs and outputs), then common engines
  (operation and maintenance manuals) and AVRs. Only public, permitted documents.
- The knowledge update script (decision 1): download → `prepare_manual.py` → extract fault / alarm
  codes, specifications, test procedures (the extraction scripts get generator versions) → compare
  → "needs review" list on the admin page → approve.
- Try: a DSE alarm code is explained from the DSE manual, and an unknown code is refused.

### G8. Missing information during a case — done 2026-12-14
- When a model-specific fact is not in the knowledge or the manuals, the AI may use the internet
  search earlier than for lifts (Part 17.2), marked unverified; then it asks for **one specific
  document** ("please send a photo of the AVR wiring diagram") (18.1). A photo of the page already
  works; PDF upload in the app comes later.
- Every gap is written to a **missing information list** on the admin page: the to-do list for the
  update script.
- Try: a controller with no manual: the AI says what it cannot confirm and asks for one document.

### G9. End of case: statuses and reports — done 2026-12-14
- Case statuses (Part 20.2): Resolved / Temporarily resolved / Partially resolved / Unresolved /
  Awaiting specialist tools / Awaiting manual / Requires manufacturer assistance. "Resolved" only
  after the check after repair.
- **Report page** (20.3): closure report or unresolved report (equipment, complaint, tree, checks
  and readings, suspected / confirmed / eliminated causes, remaining possibilities, next actions,
  references). Printable; the phone's "Save as PDF" makes the PDF. Suspected is never shown as
  confirmed. The manufacturer email stays.
- **New checking methods** a technician reports (19.2) are saved as Unverified knowledge for the
  admin to approve.
- Try: close a case as "Awaiting manual" and open its report.

### G10. Tests and release — test cases done 2026-12-14
- Test cases from Part 26 (cranks but no start, fuel filter, fuel pump, air in fuel, injector,
  temperature sensor, sudden high voltage, harmonics, controller communication, ECM code, gas start
  failure, HFO, synchronisation, new checking method, unresolved, repaired) in `tests/cases.json`
  with a module field; `run_tests.py --module generator`; the test-case collector gets a module
  choice.
- Model: Haiku first; if the tests show it is not good enough for generators, Sonnet for the
  generator module only.
- Change log, client zip.

### Not in the generator diagnosis plan
- **Preventive maintenance** (Part 29.8) and **VFD**: the next plans (below).
- **Parts catalogue look-up and compatibility check** (Part 30): needs parts catalogues first. In
  the chat the AI can already identify a part from a photo as "probable" and compare two photos.
- **Video and sound** (Part 15): video skipped (Nahid, 2026-12-16). Sound: checked 16 Dec, the
  Anthropic API takes text and pictures, not audio, so the AI cannot listen to a recorded machine
  sound; the 🎤 only turns speech into text (the phone does it). For now the technician describes
  the sound in words. Possible later experiment: a picture of the recording's sound pattern
  (spectrogram) sent as a photo; unproven, so not planned.
- In-app PDF upload, the admin "run update" button, login and roles (see the sections below).

## Preventive maintenance: what is built — M1-M6 done 2026-12-14 (more engine schedules: from the manuals)
- **M1 Schedules as files**: `modules/generator/maintenance/<id>.json`, one per engine family /
  model, with `match` like part manuals (`[{"engine_brand": "perkins", "engine_model": "1104"}]`),
  its source (manual and page) and tasks: item, operation (inspect / clean / adjust / test /
  replace), interval in running hours and / or months ("whichever comes first"), materials and
  quantities, procedure, safety, page. Status NEEDS REVIEW / VERIFIED like the component records
  (review on the admin page). A client policy schedule is marked `"policy": true` and never shown
  as the maker's requirement. Never an invented interval: no schedule = "not available".
- **M2 Service log per generator**: table `service_log` (Product Number, date, running hours,
  tasks done, parts and quantities, technician, notes); logging a service also updates the
  record's running hours.
- **M3 Due list**: for each generator its matching schedule and every task's next due (hours and
  date, whichever first) from the last logged service: OK / due soon / overdue / never recorded.
  Calculated when the page opens (no background job).
- **M4 Screens**: on the start screen a generator card shows "🔧 service due / overdue"; a
  "রক্ষণাবেক্ষণ (Maintenance)" view per generator: due list, "log a service" form (tick the tasks,
  hours, parts, notes), history. A project overview of all its generators' due items.
- **M5 AI**: the case's first note lists overdue items of this generator (a clue for diagnosis,
  for example an overdue fuel filter), labelled from the schedule's status.
- **M6 Extraction**: `scripts/extract_maintenance.py <manual.json> --pages a-b` reads a manual's
  maintenance schedule table into a schedule file (AI copies, never invents; NEEDS REVIEW);
  `update_knowledge.py` runs it when a source names `maintenance_pages`.

## Next plans
1. **Preventive maintenance** (Part 29.8), designed above: the maker's service schedule per engine model (from the
   manuals, through the update script, approved), a service log per Product Number (running hours,
   jobs done, parts replaced, technician), due / overdue list ("whichever comes first"; inspection is
   not replacement; the client's own policy kept apart from the maker's schedule). Mostly plain app
   work; calculated when the page opens.
2. **VFD module**: no full spec needed. Ask the client: are they planning a VFD spec? If not, 4
   answers are enough: (1) which brands and models, (2) which uses (lift drives only, or also pumps,
   fans / HVAC, factory machines), (3) their 10-20 most common real faults (test cases), (4)
   anything special (first set-up and parameters, parameter backup per drive). We write the
   workflows on the generator structure; the client reviews. Key safety rule: DC bus capacitors
   stay charged after power-off.

## Language option
- A বাংলা | English switch, default বাংলা, remembered on the phone and stored per case.
- The language goes into the per-turn state note, not the fixed instructions (caching).
- Texts the app shows itself must exist in both languages: opening questions of saved trees
  (today stored in Bangla), the off-topic reply, error messages, the case summary.
- Voice: speech recognition and read-aloud switch to English. English speech recognition also
  works on iPhone, so the 🎤 can be shown there in English mode.
- 22 Dec 2026: replaced by one setting for the whole app (screens, messages and answers), see `CLAUDE.md`.
- The manufacturer email stays in English in both modes.

## Later (not in the steps above)
- **In-app manual upload** (document Part 16): a technician or the admin uploads a PDF; the app
  prepares it and adds its fault codes and parts. Not internet search. The AI cost is small (a few
  US cents per manual with the current scripts; more for scanned manuals, where every page has to be
  read as a picture). The problems are: preparing takes minutes (free hosting has no background
  workers), checking that the manual fits the machine, and uploads of wrong or unshareable files.
  First version when needed: an admin-only upload page that runs the existing scripts.
- **Parts catalogue and visual parts checker** (Part 23): a list of parts per model (part numbers,
  replacement numbers, photos, compatibility) and "photograph an unknown part → identify it and find
  a compatible replacement". Photos can already be sent and the AI can describe a part (probable
  identification only). The missing piece is data: parts books per model, often not public. Build
  when there are parts catalogues to load.
- **More report types** (heavy-equipment spec Part 24: initial, progress, repair reports; DOCX):
  the generator closure and unresolved reports come first (G9); others only if the client needs
  them.

## User profiles and user management (collect here; build with login)
Already planned in `docs/PLAN_V2.md`: login, User ID, Project ID, Lift Number ID (decision 8),
Module 3 menu (settings, logout), Module 4 user understanding.
What the Generator document adds:
- **Technician profile** (Parts 13.4, 18.7, 19.8): knowledge level shown in practice (not assumed
  from education), familiar equipment types, diagnostic experience, preferred language, text or
  voice, familiarity with instruments (multimeter, clamp meter, pressure gauge, ...), topics that need
  more explanation, instruction speed, use of pictures. Beginners: simple words, one step at a time;
  experienced: technical words and values. Build from real conversations and feedback.
- **Tools the technician has** (Part 1.4, 8, 9): basic checks with ordinary tools first; instrument
  tests only if the technician has the instrument and the skill. Could be part of the profile or
  asked once per case.
- **Technician on records** (Parts 12.7, 26.7): repair records carry the technician's name or ID;
  knowledge records carry who or which process made them (audit).
- **Owner / customer** (Part 25.2): ownership or customer reference on the equipment, where
  permitted.
- **Country** (decision 7): set in the user's profile; decides the emergency number (red button and
  the AI), mains supply and standards the AI assumes, and the default language. How to build it:
  the country goes into the case when it starts and into the per-turn state note (or one set of
  fixed instructions per country, still cached), not the shared fixed text; the red button reads the
  number from the user's profile and keeps a built-in fallback that works without the server.
- **Roles:** user (technician) and admin built 2026-12-22 (`app/accounts.py`), perhaps client / reviewer (who approves trees).
  Admin only: run the knowledge update (shows what it will search and the approximate cost first;
  decision 1).
- **Per-technician history and statistics:** cases, solved rate; useful for the learning module.
- **Equipment profile** (Part 25.2): maker, model, serial, year, engine, controller, hours, linked to
  a project; its service history (problems, codes, repairs, parts replaced, repeat faults).
- Privacy: technician profiles are personal data; decide who can see them before building.

## Open questions
- Product Numbers (numbering scheme, generators per project): ask the client after the first
  version (Nahid, 2026-12-14).
- The client reviews the generic component records (G6) when needed.

## The first users' equipment (the client's business, hemsbd.com, read 2026-12-14; only decides which manuals come first: MAD AI itself is for any user and company)
- Diesel generator sets 20-2000 kVA (prime), 50 / 60 Hz, assembled in China; one gas range ("MWM
  Gas"). Options: canopy, ATS / AMF, battery charger.
- Engines: Cummins, Perkins, Ricardo, Volvo, Deutz, MAN, Doosan, Mitsubishi, Scania, Jichai, Kofo,
  Lovol, Ningdong, Quanchai, Wandi.
- Alternators: Stamford, Leroy Somer, Marathon, Mecc Alte (also Engga, Siemens named).
- Controllers: ComAp, Deep Sea (DSE).
- Lifts: Glide (Megmeet controller = our Smile3000, Wittur machine and doors), Hosting, SRL, HEMS.
- Services: installation, commissioning, preventive maintenance, 24/7 support, spare parts.
- First manuals (G7): DSE and ComAp controllers; Stamford and Leroy Somer AVRs; Cummins, Perkins,
  Ricardo engines.
