# Generator manuals: how to add them (plan G7)

A generator case uses the manuals of **its own parts**: the controller, the AVR, the engine, the
alternator. Which ones is decided by the generator's record (the "রেকর্ড" form on the start
screen): a manual is used when its `match` fits the record. So one DSE7320 manual serves every
generator that has a DSE7320, in every project.

Manuals are copyrighted: they stay on this computer (and in the client zip), never in git.

## 1. Get the PDF

Official sources first. Some makers need a free account (they do not allow downloads without
one; do not use tricks to get around it):

| Part | Maker's site | Account? | Documents to download first |
|---|---|---|---|
| Controller DSE (Deep Sea) | deepseaelectronics.com → product → Downloads | free registration | DSE7310 MKII / DSE7320 MKII Operator Manual (057-253); DSE6110 / 6120 MKIII Operator Manual; DSE4510 / 4520 MKII Operator Manual |
| Controller ComAp | comap-control.com → product → Manuals | free login | InteliLite AMF25 Global Guide (or InteliLite 4 AMF25 Global Guide, whichever the sets have) |
| Controller SmartGen | smartgen.com.cn (or smartgen.cn) → Download | check | HGM6120 / HGM6110 user manual |
| AVR Stamford | stamford-avk.com (Cummins Generator Technologies) | check | SX460, AS440, MX341 / MX321 manuals |
| AVR Leroy Somer | leroy-somer.com / Nidec documentation | check | R250, R450 (done for testing: R250, a distributor copy) |
| AVR Mecc Alte | meccalte.com → Downloads | check | DSR / DER1 manuals |
| Engine Cummins | quickserve.cummins.com | account | Operation and Maintenance manual of the engine family |
| Engine Perkins | perkins.com / dealer | check | Operation and Maintenance manual (1100, 1300, 2000 series) |
| Engine Ricardo / Chinese makes | the generator supplier | ask the supplier | Operation manual with alarm and maintenance tables |

**Prepared so far (16 Dec 2026, all public copies, listed in `modules/generator/sources.json`):**
SmartGen HGM6100N series controller (34 alarms), Perkins 1104D and 2506D-E15TA engines (both with
maintenance schedules), Stamford UC224 / UC274 alternator manual UCH-027 (SX460, SX440, SX421, MX341,
MX321 AVR fault finding), Leroy Somer R250, Mecc Alte DSR (8 alarms), Marathon SE350. Not public:
DSE, ComAp (free account), Cummins (account), Stamford AS440 and S4-S6, Mecc Alte DER1, Perkins 1100 /
1300 / 2206 (only on document-sharing sites, which we do not use).

MAD AI is for any user in any country: over time, add the makes your users have. For the first
users (the client's sets: ComAp or DSE controllers; Stamford, Leroy Somer, Marathon or Mecc Alte
alternators) start with those.

## 2. Put it in its own folder

One folder per part model in `manuals/`, named `gen-<part>-<brand>-<model>`, for example
`manuals/gen-controller-dse-7320/`. Copy the PDF there and write `equipment.json`:

```json
{
  "name": "DSE7310 MKII / DSE7320 MKII controller",
  "category": "Generator controller",
  "brand": "Deep Sea Electronics (DSE)",
  "model": "DSE7320 MKII",
  "module": "generator",
  "component": "controller",
  "match": [{"controller_model": "7320"}, {"controller_model": "7310"}],
  "notes": "Operator manual 057-253, issue N, downloaded from deepseaelectronics.com on <date>."
}
```

- `component`: controller, engine, avr, alternator, ats, ...
- `match`: which generator records it fits. Each `{field: text}` alternative fits when the
  record's field contains the text (spaces, dashes and capitals do not matter). The field names
  are the keys in `modules/generator/record.json` (controller_model, avr_model, engine_model,
  alternator_model, engine_brand, ...). An engine manual for a whole family can match on the
  brand and part of the model: `{"engine_brand": "perkins", "engine_model": "1104"}`.

## 3. Prepare it (in the project folder, one command at a time)

```
.venv/bin/python scripts/prepare_manual.py manuals/gen-controller-dse-7320/<file>.pdf
.venv/bin/python scripts/extract_fault_codes.py manuals/gen-controller-dse-7320/<file>.manual.json --pages <first>-<last>
.venv/bin/python scripts/prepare_page_images.py manuals/gen-controller-dse-7320/<file>.pdf
```

- `--pages`: the pages of the alarm / fault list (look in the PDF; for DSE the "Alarms" chapter).
  The script reads alarm names as codes ("Low Oil Pressure") and gives each a shared fault name.
- It prints entries that need a closer look; open `/admin/faults` to check the list.
- Restart the app. Every generator whose record fits now uses the manual.

## Or let the update script do steps 1-3 (public documents)

For a document that can be downloaded without a login, add an entry to
`modules/generator/sources.json` (its address, folder, file name, `equipment` with `match`, and
`fault_pages`), then run:

```
.venv/bin/python scripts/update_knowledge.py generator            # new documents
.venv/bin/python scripts/update_knowledge.py generator --check    # also changed files on the sites
```

It downloads, prepares and extracts, keeps the earlier edition as `.previous.pdf` when a file
changed, refuses login pages (those are downloaded by hand), and at the end lists the open
"missing information" from cases: the next documents to look for. Run it now and then (manuals
rarely change); later an admin button can run it.

## Maintenance schedules (from engine manuals)

An engine's Operation and Maintenance manual has a "Maintenance Interval Schedule" table. Copy it
into a schedule file (every generator whose record fits then gets its due list):

```
.venv/bin/python scripts/extract_maintenance.py manuals/gen-engine-perkins-1104d/<file>.manual.json \
    --pages 50-51 --id perkins-1104d --title "Perkins 1104D: maintenance interval schedule" \
    --match engine_brand=perkins,engine_model=1104D
```

Then open `/admin/maintenance`, compare it with the manual page, and approve it. A company's own service
policy can be written as its own file with `"policy": true`: it is shown as the client's policy,
never as the maker's requirement.

## 4. Check it worked

Open a generator whose record has that model, start a case, and ask about one alarm from the
manual: the AI should explain it from the manual. In `/admin/faults` the new list appears.
