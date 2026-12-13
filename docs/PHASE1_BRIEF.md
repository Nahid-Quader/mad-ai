# MAD AI Phase 1: product brief

## Goal
Prove that technicians in Bangladesh can solve real elevator faults with an AI assistant that
talks to them in Bangla and answers from the exact manual of the machine in front of them.

**Success (proposed, to confirm with Nahid):** in the pilot, at least 7 of 10 real faults are
solved with the app's guidance, no unsafe advice is given, and technicians keep using it
without being asked.

## Users
Experienced elevator technicians in Bangladesh, working at the machine, on a phone, often with
weak internet. The first pilot is limited to experienced technicians, and one of them checks the
safety answers before field use (there is no dedicated expert reviewer).

## Phase 1 scope (must have)
1. **Phone-friendly web app** (works in the phone browser; no app store).
2. **Start a case in three steps:** pick the equipment model, enter the site/project, then talk.
3. **Guided diagnosis chat** in Bangla by default (English on request), English technical terms
   and fault codes kept as written. The AI asks questions and requests tests one step at a time.
4. **Answers from the manual with page references.** Manuals are English PDFs in a folder per
   equipment model. If the manual does not cover it, the AI says so.
5. **Photo upload** for nameplates, fault displays, boards, wiring.
6. **Safety rules first** (see CLAUDE.md), plus a red emergency button with fixed guidance that
   works without the AI.
7. **Evidence labels:** Fact / Technician report / Hypothesis (High, Moderate, Low) / Unknown.
8. **Short case summary** at the end (made by the smaller, cheaper model).
9. **Technician feedback when a case closes:** Was it fixed (yes / partly / no)? What was the
   real cause? Any other comments? (The "was any advice wrong or unsafe" question was removed
   by Nahid's decision.)
10. A simple **admin page** to read cases and feedback and download them as CSV.
11. **Learning sessions** (added by Nahid; timing to be decided): besides fixing faults, a
    technician can learn, for example upload a lift control circuit and ask "teach me how this
    circuit works". The AI explains the real drawing, identifies components, traces the circuit,
    explains the operating sequence and asks questions to check understanding.
12. **Electrical drawing understanding** in both diagnosis and learning: read uploaded circuit
    drawings (photos or PDF) and say honestly what is and is not readable.
    See Milestone 4b in BUILD_PLAN.md.

## Later (not Phase 1)
PDF case report, login and user accounts, voice input (Bangla speech), several problems per
visit, equipment lifetime history, engineering calculator, Mother AI admin portal for manuals,
payments, ads, Android app, offline on-device AI.

## Known open items
- **Real manuals:** which elevator brands and models come first, and do we have the right to use
  their manuals? First: Megmeet Smile3000 (`manuals/smile3000`). The fictional sample manual was removed.
- **20 to 30 past fault cases** with known root cause, to test accuracy before the pilot (Nahid will provide later).
- **Privacy:** photos and site names go to the Anthropic API during the pilot. When a technician uses
  the 🎤 voice button, Chrome sends the recording to Google's speech service to turn it into text. Tell technicians not
  to photograph people or private documents.
- **Hosting:** free hosting tiers may wipe the SQLite file on restart. Download the CSV from
  /admin regularly, or move to a persistent disk later.

## Costs
Anthropic API is billed per use, separately from any AI subscription. Rough guide: one case of
about 15 messages with a manual loaded costs a few US cents to about $2, depending on manual size
and photos. Prototype testing: roughly $5 to $30 in total. Set a monthly spend limit in the
Anthropic Console.
