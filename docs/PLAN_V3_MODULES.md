# MAD AI version 3 plan: modules (Generator first) and language choice

Sources: the client's document "MAD AI generator module.docx" (31 parts; its content turned out
to be the heavy-equipment spec), discussed with Nahid on 2026-12-14. The client will send the real
generator spec soon; this plan is finished then. The lift work (version 2, `docs/PLAN_V2.md`) becomes the first module; Generator is the
second. More modules (heavy equipment, home appliances, ...) must be addable later without
changing code.

## Decisions (Nahid, 2026-12-14)
1. **No Mother AI / Child AI.** The document's self-learning research system is not built. The aim
   is only to keep each module's information up to date, and that is done by:
   - manuals added by a person and prepared with the existing scripts;
   - workflows changed by adding the next version file (`workflows/README.md`);
   - learning from real cases (saved trees, experience, technicians' real causes), as for lifts.
   There is no local (on-device) AI; everything uses the Anthropic API.
2. **Next module: Generator.** The client sends its spec soon. "MAD AI generator module.docx" is
   the heavy-equipment spec (excavators, hydraulics, undercarriage); keep it for a later Heavy
   Equipment module. Its method (identify, classify, tree, basic checks before instrument tests,
   cause before repair, check after repair) applies to every module.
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

## Build steps (in order; each ends with something to try)
1. **Module layer, lifts as module 1.** `modules/<id>/` with a settings file (names in Bangla and
   English, the AI's expert role, topic filter text, off-topic reply, safety rules, emergency screen
   text), its own `workflows/` and `manuals/`. Start screen: module → equipment → project.
   `cases.module`; trees, experience and knowledge kept per module. The fixed AI instructions are
   built per module (still the same text for every request of a module, so caching keeps working).
   Lifts must work exactly as before.
2. **Language choice (Bangla / English).** See "Language option" below.
3. **Equipment without a prepared manual.** An "other model" choice (brand + model typed). The AI
   works from general engineering knowledge, marks it (সাধারণ জ্ঞান) / Hypothesis, never invents
   machine values, and asks for the manual.
4. **Generator workflows** (`modules/generator/workflows/*.v1.md`), from the client's document:
   identify the machine (only what is needed), classify (system, symptom, operating condition),
   problem tree, basic checks with ordinary tools before instrument tests, cause before repair,
   repair, **check after repair** (new stage: a case is not solved just because a part was
   replaced), unresolved → report. Confidence words map to ours: Confirmed = Fact, Strongly
   suspected = Hypothesis (High), Possible = Hypothesis (Moderate/Low), Unknown = Unknown.
5. **Generator safety rules and emergency screen.** Red button keeps working without the AI.
6. **Generator topic filter and off-topic reply.**
7. **Unit / serial number and running hours** on a case (optional), so the history of one machine
   inside a project can be shown (document Part 25; the same idea as the "Lift Number ID" in
   `docs/PLAN_V2.md`).
8. **Manuals:** internet research (worldwide sources) for the most common generators and
   controllers, the ones used in Bangladesh first; download, prepare (prepare_manual → extract_fault_codes → extract_knowledge →
   prepare_page_images). The fault code extractor may need changes for generator controller alarm
   lists and engine ECU codes.
9. **Test cases per module** (`tests/cases.json` gets a module field, `run_tests.py --module`); the
   test-case collector form gets a module choice.
10. Change log, client zip.

## Language option
- A বাংলা | English switch, default বাংলা, remembered on the phone and stored per case.
- The language goes into the per-turn state note, not the fixed instructions (caching).
- Texts the app shows itself must exist in both languages: opening questions of saved trees
  (today stored in Bangla), the off-topic reply, error messages, the case summary.
- Voice: speech recognition and read-aloud switch to English. English speech recognition also
  works on iPhone, so the 🎤 can be shown there in English mode.
- Screen labels stay as they are now (Bangla with English in brackets); a full English screen comes
  with the settings menu (`docs/PLAN_V2.md` Module 3).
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
- **Reports** (Part 24): initial, progress, repair, after-repair check and unresolved reports for
  owners, manufacturers and specialists, with photos. Today: the case summary and the manufacturer
  email. Cheapest way: a printable report page; the phone's "Print → Save as PDF" makes the PDF
  (no PDF library, Bangla shows correctly). DOCX only if the client really needs it.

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
- **Roles:** technician, admin (today `ADMIN_CODE`), perhaps client / reviewer (who approves trees).
- **Per-technician history and statistics:** cases, solved rate; useful for the learning module.
- **Equipment profile** (Part 25.2): maker, model, serial, year, engine, controller, hours, linked to
  a project; its service history (problems, codes, repairs, parts replaced, repeat faults).
- Privacy: technician profiles are personal data; decide who can see them before building.

## Open questions
- Wait for the client's generator spec (coming soon), then finalise this plan. Expected generator
  systems: engine, fuel, cooling, lubrication, starting and battery, alternator and AVR, controller
  and protections, changeover / ATS and mains, load.
- Which generators, engines and controllers are most common at the client's sites?
