# MAD AI workflows

The owner's workflows: the fixed order of work for each kind of problem. The AI follows the
active version of each one. Written from the client's document "MAD AI add 1" (Module 1) with
Nahid's decisions of 2026-12-13 (see `docs/PLAN_V2.md`).

## Files
- `rules.vN.md`: rules for every workflow (communication, evidence, knowledge, safety).
- `error_code.vN.md`: a fault code is shown (11 stages).
- `physical.vN.md`: physical or mechanical problem, no fault code.
- `electrical.vN.md`: electrical, electronics or circuit problem, no fault code.
- `general.vN.md`: a question that is not a fault (how to do something, settings, learning).

## Versions are never changed or deleted
- To change a workflow, **copy the newest file to the next number** (for example
  `error_code.v1.md` → `error_code.v2.md`) and edit the copy. Leave the old file as it is.
- When the app starts, it stores every new file in the database. A new highest version becomes
  the active one.
- To go back to an old version (restore), copy it to the next number, for example
  `error_code.v1.md` → `error_code.v3.md`. Workflows are not shown on the admin page (Nahid's
  decision; a page can be added later if needed).
- If an existing file is edited, the app keeps the stored version and prints a warning: versions
  never change once stored.
- The first line (`# ...`) is the workflow's title.
