"""Tiny SQLite store for cases, messages and feedback."""

import json
import sqlite3
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone

from . import config


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


@contextmanager
def connect():
    config.DATA_DIR.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(config.DB_PATH)
    conn.row_factory = sqlite3.Row
    try:
        yield conn
        conn.commit()
    finally:
        conn.close()


def init():
    with connect() as c:
        c.executescript(
            """
            CREATE TABLE IF NOT EXISTS cases (
                id TEXT PRIMARY KEY,
                created_at TEXT NOT NULL,
                equipment_id TEXT NOT NULL,
                equipment_name TEXT NOT NULL,
                site TEXT,
                technician TEXT,
                status TEXT NOT NULL DEFAULT 'open',
                summary TEXT,
                closed_at TEXT
            );
            CREATE TABLE IF NOT EXISTS messages (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                case_id TEXT NOT NULL REFERENCES cases(id),
                created_at TEXT NOT NULL,
                role TEXT NOT NULL,          -- 'user' or 'assistant'
                api_content TEXT NOT NULL,   -- exact content blocks sent to / received from the AI (JSON)
                display_text TEXT NOT NULL,  -- what the screen shows
                citations TEXT,              -- JSON list of manual page citations
                photo_count INTEGER NOT NULL DEFAULT 0,
                model TEXT,
                usage TEXT,
                hidden INTEGER NOT NULL DEFAULT 0  -- 1 = AI's manual look-up, not shown on screen
            );
            CREATE TABLE IF NOT EXISTS feedback (
                case_id TEXT PRIMARY KEY REFERENCES cases(id),
                created_at TEXT NOT NULL,
                fixed TEXT NOT NULL,         -- 'yes' | 'partly' | 'no'
                real_cause TEXT,
                bad_advice TEXT NOT NULL,    -- 'no' | 'wrong' | 'unsafe'
                bad_advice_details TEXT,
                comments TEXT
            );
            -- Old: technicians' 👍 / 👎 per answer (removed from the app 2026-12-13; kept for old data).
            CREATE TABLE IF NOT EXISTS ratings (
                message_id INTEGER PRIMARY KEY REFERENCES messages(id),
                case_id TEXT NOT NULL REFERENCES cases(id),
                created_at TEXT NOT NULL,
                rating TEXT NOT NULL,        -- 'good' | 'bad'
                comment TEXT,                -- what was wrong (optional)
                correct_answer TEXT          -- the right answer, from the technician (optional)
            );
            -- Every version of every workflow (workflows/*.md). Rows are never changed or
            -- deleted (client's rule); only which version is active changes.
            CREATE TABLE IF NOT EXISTS workflows (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                kind TEXT NOT NULL,          -- 'rules' | 'error_code' | 'physical' | 'electrical' | 'general'
                version INTEGER NOT NULL,
                title TEXT NOT NULL,
                body TEXT NOT NULL,
                source TEXT NOT NULL,        -- 'owner' (a file in workflows/) | 'ai' (learned, later)
                created_at TEXT NOT NULL,
                active INTEGER NOT NULL DEFAULT 0,
                UNIQUE (kind, version)
            );
            -- Where each case is: workflow, stage, its problem tree and the questions still to ask.
            CREATE TABLE IF NOT EXISTS case_state (
                case_id TEXT PRIMARY KEY REFERENCES cases(id),
                versions TEXT NOT NULL,       -- JSON {workflow kind: version} fixed at case start
                workflow TEXT NOT NULL DEFAULT '',
                stage TEXT NOT NULL DEFAULT 'confirm',
                fault_code TEXT NOT NULL DEFAULT '',
                concept_id TEXT NOT NULL DEFAULT '',
                tree_id INTEGER,              -- the saved tree the case started from (or made)
                tree TEXT NOT NULL DEFAULT '[]',     -- JSON causes, each with its status now
                current TEXT,                 -- JSON the ask on screen, waiting for an answer
                queue TEXT NOT NULL DEFAULT '[]',    -- JSON asks still to come
                answers TEXT NOT NULL DEFAULT '[]',  -- JSON tap answers not yet sent to the AI
                opening_used INTEGER NOT NULL DEFAULT 0,  -- 1 = the fault's opening questions were given
                mode TEXT NOT NULL DEFAULT 'diagnostic',  -- 'auto' (likely solutions first) | 'diagnostic' (step by step)
                updated_at TEXT NOT NULL
            );
            -- Everything learned in a case, in order. Only added to, never changed (client's rule 3).
            CREATE TABLE IF NOT EXISTS evidence (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                case_id TEXT NOT NULL REFERENCES cases(id),
                created_at TEXT NOT NULL,
                stage TEXT NOT NULL,
                kind TEXT NOT NULL,           -- 'message' | 'answer' | 'recorded' | 'cause' | 'stage' | 'rule'
                text TEXT NOT NULL
            );
            -- Saved problem trees, one line per version, per shared fault name (concept). The newest
            -- active version is where every case of that fault starts. Never changed or deleted.
            CREATE TABLE IF NOT EXISTS trees (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                concept_id TEXT NOT NULL,
                version INTEGER NOT NULL,
                equipment_id TEXT NOT NULL,   -- the controller it was made on
                source TEXT NOT NULL,         -- 'learned' (made by the AI in a case) | 'owner'
                causes TEXT NOT NULL,         -- JSON list of causes (no status)
                opening TEXT NOT NULL,        -- JSON list of opening asks
                case_id TEXT,                 -- the case that made it
                created_at TEXT NOT NULL,
                active INTEGER NOT NULL DEFAULT 1,
                UNIQUE (concept_id, version)
            );
            -- Experience table (client's document): what each finished case found and did, so
            -- later cases of the same fault know which causes were really the cause.
            CREATE TABLE IF NOT EXISTS experience (
                case_id TEXT PRIMARY KEY REFERENCES cases(id),
                concept_id TEXT NOT NULL,     -- '' when the case had no known fault code
                equipment_id TEXT NOT NULL,
                fault_code TEXT NOT NULL,
                tree_id INTEGER,
                causes TEXT NOT NULL,         -- JSON [{"id", "cause", "status"}] suspected / confirmed
                fix TEXT NOT NULL,            -- the repair steps done (from the evidence)
                result TEXT NOT NULL DEFAULT '',   -- technician's feedback: yes | partly | no | ''
                real_cause TEXT NOT NULL DEFAULT '',
                real_cause_id TEXT NOT NULL DEFAULT '',  -- the tree cause it matches ('' = none)
                updated_at TEXT NOT NULL
            );
            -- The client's generic knowledge tables in one table (the document allows any storage):
            -- kind 'physical' (Physical / Mechanical Problem table), 'electrical' (Electrical /
            -- Electronics / Circuit Problem table), 'part' (Parts table), 'question' (Other
            -- Question table). Filled from manuals (Step 7) and from solved cases.
            CREATE TABLE IF NOT EXISTS knowledge (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                kind TEXT NOT NULL,
                subject TEXT NOT NULL,        -- item / part / question
                problem TEXT NOT NULL DEFAULT '',   -- problem details / error names
                check_how TEXT NOT NULL DEFAULT '', -- how to check
                solution TEXT NOT NULL DEFAULT '',
                equipment_id TEXT NOT NULL DEFAULT '',  -- '' = any lift
                source TEXT NOT NULL,         -- 'case:<id>' | 'manual:<file>' | 'owner'
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                UNIQUE (kind, subject, problem, equipment_id)
            );
            """
        )
        # Databases made before the 'hidden' column existed: add it.
        cols = [r["name"] for r in c.execute("PRAGMA table_info(messages)")]
        if "hidden" not in cols:
            c.execute("ALTER TABLE messages ADD COLUMN hidden INTEGER NOT NULL DEFAULT 0")
        # Databases made before the technician's right answer was asked for: add the column.
        cols = [r["name"] for r in c.execute("PRAGMA table_info(ratings)")]
        if "correct_answer" not in cols:
            c.execute("ALTER TABLE ratings ADD COLUMN correct_answer TEXT")
        # Step 2 of the version 2 plan: messages shown on screen but never sent to the AI (the
        # app's own question bubbles and tap answers), and what the screen needs with a message.
        cols = [r["name"] for r in c.execute("PRAGMA table_info(messages)")]
        if "local" not in cols:
            c.execute("ALTER TABLE messages ADD COLUMN local INTEGER NOT NULL DEFAULT 0")
        if "meta" not in cols:
            c.execute("ALTER TABLE messages ADD COLUMN meta TEXT")
        cols = [r["name"] for r in c.execute("PRAGMA table_info(case_state)")]
        if "opening_used" not in cols:
            c.execute("ALTER TABLE case_state ADD COLUMN opening_used INTEGER NOT NULL DEFAULT 0")
        if "mode" not in cols:  # Auto mode (26 Dec): cases from before it are step by step
            c.execute("ALTER TABLE case_state ADD COLUMN mode TEXT NOT NULL DEFAULT 'diagnostic'")
        # Step 6: a readable name for each saved tree (fault name, or a problem without a code).
        cols = [r["name"] for r in c.execute("PRAGMA table_info(trees)")]
        if "title" not in cols:
            c.execute("ALTER TABLE trees ADD COLUMN title TEXT NOT NULL DEFAULT ''")
        # Modules (version 3 plan, G1): which module a case and its learned knowledge belong to.
        # Everything made before modules existed is lift data. (Saved trees need no column: a
        # generator fault's id starts with "generator:", see modules.concept_id.)
        for table in ("cases", "experience", "knowledge"):
            cols = [r["name"] for r in c.execute(f"PRAGMA table_info({table})")]
            if "module" not in cols:
                c.execute(f"ALTER TABLE {table} ADD COLUMN module TEXT NOT NULL DEFAULT 'lift'")
        # G2: the machine a case is about (a generator's Product Number), and the machines.
        cols = [r["name"] for r in c.execute("PRAGMA table_info(cases)")]
        if "unit_id" not in cols:
            c.execute("ALTER TABLE cases ADD COLUMN unit_id TEXT NOT NULL DEFAULT ''")
        # G3: the case's language (bn = Bangla, en = English) and the language a tree's opening
        # questions were written in; translations of the app's own texts are kept, made once.
        cols = [r["name"] for r in c.execute("PRAGMA table_info(cases)")]
        if "language" not in cols:
            c.execute("ALTER TABLE cases ADD COLUMN language TEXT NOT NULL DEFAULT 'bn'")
        if "situation" not in cols:  # asked before the chat (app/situation.py), JSON
            c.execute("ALTER TABLE cases ADD COLUMN situation TEXT NOT NULL DEFAULT ''")
        cols = [r["name"] for r in c.execute("PRAGMA table_info(trees)")]
        if "lang" not in cols:
            c.execute("ALTER TABLE trees ADD COLUMN lang TEXT NOT NULL DEFAULT 'bn'")
        c.execute("CREATE TABLE IF NOT EXISTS translations (lang TEXT NOT NULL, source TEXT NOT NULL,"
                  " text TEXT NOT NULL, PRIMARY KEY (lang, source))")
        # The admin's changes to the websites the AI may search (app/sites.py).
        c.execute("CREATE TABLE IF NOT EXISTS internet_sites (module TEXT NOT NULL, site TEXT NOT NULL,"
                  " state TEXT NOT NULL, by TEXT NOT NULL, at TEXT NOT NULL, PRIMARY KEY (module, site))")
        # G6: a person's review of each component record (the records are files in
        # modules/<id>/components/). content_hash: the record as it was approved; an edited
        # record no longer matches and is "needs review" again.
        # G8: facts about a machine the AI needed but could not find (the spec's knowledge gaps):
        # the to-do list for the next manual research. status: open | done | ignored.
        c.execute("CREATE TABLE IF NOT EXISTS knowledge_gaps (id INTEGER PRIMARY KEY AUTOINCREMENT,"
                  " module TEXT NOT NULL, item TEXT NOT NULL, equipment TEXT NOT NULL DEFAULT '',"
                  " case_id TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'open', created_at TEXT NOT NULL)")
        # G9: the module's detailed case status (generator spec Part 20.2) and whether the repair
        # was tested afterwards (a part replaced is not a fault solved, Part 25.7).
        cols = [r["name"] for r in c.execute("PRAGMA table_info(feedback)")]
        if "status" not in cols:
            c.execute("ALTER TABLE feedback ADD COLUMN status TEXT NOT NULL DEFAULT ''")
        if "verified" not in cols:
            c.execute("ALTER TABLE feedback ADD COLUMN verified TEXT NOT NULL DEFAULT ''")
        if "rating" not in cols:  # 1 to 5 stars for the solution, 0 = not rated
            c.execute("ALTER TABLE feedback ADD COLUMN rating INTEGER NOT NULL DEFAULT 0")
        # G9b: checking methods technicians found in the field (spec Part 19.2): a person approves
        # them before they become knowledge the AI uses. status: open | approved | rejected.
        c.execute("CREATE TABLE IF NOT EXISTS field_findings (id INTEGER PRIMARY KEY AUTOINCREMENT,"
                  " module TEXT NOT NULL, case_id TEXT NOT NULL, equipment TEXT NOT NULL DEFAULT '',"
                  " text TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'open', created_at TEXT NOT NULL)")
        # M2: each machine's service log (preventive maintenance, generator spec Part 29.8).
        # tasks: JSON list of "<schedule id>/<task id>" done in this service.
        c.execute("CREATE TABLE IF NOT EXISTS service_log (id INTEGER PRIMARY KEY AUTOINCREMENT,"
                  " module TEXT NOT NULL, unit_id TEXT NOT NULL, date TEXT NOT NULL, hours REAL,"
                  " tasks TEXT NOT NULL DEFAULT '[]', parts TEXT NOT NULL DEFAULT '',"
                  " technician TEXT NOT NULL DEFAULT '', notes TEXT NOT NULL DEFAULT '',"
                  " created_at TEXT NOT NULL)")
        # User accounts (app/accounts.py). login: the email address, in small letters (the first
        # admin is "admin" until they give theirs). status: unverified (email not checked yet) |
        # new (waits for an admin) | active | suspended. role: user | admin. password_hash is empty
        # for somebody who only uses Google / Microsoft / Facebook.
        c.execute("CREATE TABLE IF NOT EXISTS users (id INTEGER PRIMARY KEY AUTOINCREMENT,"
                  " name TEXT NOT NULL, login TEXT NOT NULL UNIQUE, password_hash TEXT NOT NULL,"
                  " role TEXT NOT NULL DEFAULT 'user', status TEXT NOT NULL DEFAULT 'new',"
                  " must_change INTEGER NOT NULL DEFAULT 0, country TEXT NOT NULL DEFAULT '',"
                  " language TEXT NOT NULL DEFAULT 'bn', created_at TEXT NOT NULL,"
                  " last_login TEXT NOT NULL DEFAULT '', reset_asked_at TEXT NOT NULL DEFAULT '',"
                  " phone TEXT NOT NULL DEFAULT '', email_verified INTEGER NOT NULL DEFAULT 0)")
        # An optional short name to log in with instead of the email address.
        if "username" not in [r["name"] for r in c.execute("PRAGMA table_info(users)")]:
            c.execute("ALTER TABLE users ADD COLUMN username TEXT NOT NULL DEFAULT ''")
        c.execute("CREATE UNIQUE INDEX IF NOT EXISTS users_username ON users(username) WHERE username != ''")
        # Which Google / Microsoft / Facebook person belongs to which account (app/social.py).
        c.execute("CREATE TABLE IF NOT EXISTS identities (provider TEXT NOT NULL, subject TEXT NOT NULL,"
                  " user_id INTEGER NOT NULL REFERENCES users(id), created_at TEXT NOT NULL,"
                  " PRIMARY KEY (provider, subject))")
        # Links sent by email. kind: verify | reset. Only a fingerprint of the link is kept.
        c.execute("CREATE TABLE IF NOT EXISTS email_links (token_hash TEXT PRIMARY KEY, kind TEXT NOT NULL,"
                  " user_id INTEGER NOT NULL REFERENCES users(id), created_at TEXT NOT NULL)")
        c.execute("CREATE TABLE IF NOT EXISTS sessions (token_hash TEXT PRIMARY KEY,"
                  " user_id INTEGER NOT NULL REFERENCES users(id), created_at TEXT NOT NULL,"
                  " last_used TEXT NOT NULL, device TEXT NOT NULL DEFAULT '')")
        c.execute("CREATE TABLE IF NOT EXISTS audit_log (id INTEGER PRIMARY KEY AUTOINCREMENT,"
                  " at TEXT NOT NULL, actor_id INTEGER, actor TEXT NOT NULL, action TEXT NOT NULL,"
                  " target TEXT NOT NULL DEFAULT '', details TEXT NOT NULL DEFAULT '')")
        # Whose case it is. Empty: made before accounts existed, or imported (only admins see it).
        cols = [r["name"] for r in c.execute("PRAGMA table_info(cases)")]
        if "user_id" not in cols:
            c.execute("ALTER TABLE cases ADD COLUMN user_id INTEGER")
        c.execute("CREATE TABLE IF NOT EXISTS component_reviews (module TEXT NOT NULL,"
                  " comp_id TEXT NOT NULL, status TEXT NOT NULL, content_hash TEXT NOT NULL,"
                  " note TEXT NOT NULL DEFAULT '', at TEXT NOT NULL, PRIMARY KEY (module, comp_id))")
        c.executescript(
            """
            -- One row per machine (generator spec Part 3.2 and 4: every generator has its own
            -- identity, record and history). unit_id = the client's Product Number.
            CREATE TABLE IF NOT EXISTS units (
                module TEXT NOT NULL,
                unit_id TEXT NOT NULL,
                project TEXT NOT NULL DEFAULT '',
                name TEXT NOT NULL DEFAULT '',
                record TEXT NOT NULL DEFAULT '{}',  -- JSON {field: {"value", "source", "at"}}
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                PRIMARY KEY (module, unit_id)
            );
            """
        )


def create_case(equipment_id, equipment_name, site, technician, module="lift", unit_id="",
                language="bn", user_id=None, situation=None) -> str:
    case_id = uuid.uuid4().hex[:12]
    with connect() as c:
        c.execute(
            "INSERT INTO cases (id, created_at, equipment_id, equipment_name, site, technician, module,"
            " unit_id, language, user_id, situation) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (case_id, _now(), equipment_id, equipment_name, site, technician, module, unit_id, language, user_id,
             json.dumps(situation, ensure_ascii=False) if situation else ""),
        )
    return case_id


def set_case_language(case_id, language):
    with connect() as c:
        c.execute("UPDATE cases SET language = ? WHERE id = ?", (language, case_id))


def translate_shown_asks(case_id, old, new):
    """The questions on the screen in the other language. Only what the screen shows changes; what the
    AI wrote (api_content) stays exactly as it was."""
    with connect() as c:
        r = c.execute("SELECT id, display_text, meta FROM messages WHERE case_id = ? AND role = 'assistant'"
                      " AND hidden = 0 ORDER BY id DESC LIMIT 1", (case_id,)).fetchone()
        meta = json.loads((r and r["meta"]) or "{}")
        if (meta.get("ask") or {}).get("text") != old[0]["text"]:
            return
        text, shown = r["display_text"], len(meta.get("asks") or [0])
        for a, b in zip(old[:shown], new):
            text = text.replace(a["text"], b["text"])
        meta["ask"] = new[0]
        if meta.get("asks"):
            meta["asks"] = new[:shown]
        c.execute("UPDATE messages SET display_text = ?, meta = ? WHERE id = ?",
                  (text, json.dumps(meta, ensure_ascii=False), r["id"]))


def add_service(module, unit_id, date, hours, tasks, parts="", technician="", notes=""):
    with connect() as c:
        cur = c.execute("INSERT INTO service_log (module, unit_id, date, hours, tasks, parts, technician,"
                        " notes, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                        (module, unit_key(unit_id), date, hours, json.dumps(tasks), parts[:1000],
                         technician[:100], notes[:2000], _now()))
        return cur.lastrowid


def list_services(module, unit_id):
    """A machine's services, newest first (by service date, then by when they were logged)."""
    with connect() as c:
        rows = c.execute("SELECT * FROM service_log WHERE module = ? AND unit_id = ?"
                         " ORDER BY date DESC, id DESC", (module, unit_key(unit_id))).fetchall()
    return [dict(r, tasks=json.loads(r["tasks"] or "[]")) for r in rows]


def add_field_finding(module, case_id, equipment, text):
    with connect() as c:
        c.execute("INSERT INTO field_findings (module, case_id, equipment, text, created_at)"
                  " VALUES (?, ?, ?, ?, ?)", (module, case_id, equipment[:200], text[:2000], _now()))


def list_field_findings(status=None):
    with connect() as c:
        rows = c.execute("SELECT * FROM field_findings ORDER BY created_at DESC").fetchall()
    return [dict(r) for r in rows if status is None or r["status"] == status]


def set_field_finding(finding_id, status):
    with connect() as c:
        c.execute("UPDATE field_findings SET status = ? WHERE id = ?", (status, finding_id))
        row = c.execute("SELECT * FROM field_findings WHERE id = ?", (finding_id,)).fetchone()
    return dict(row) if row else None


def add_knowledge_gap(module, item, equipment, case_id):
    """Record a missing fact once per case (the same gap in the same case is not repeated)."""
    item = " ".join(item.split())[:300]
    with connect() as c:
        if c.execute("SELECT 1 FROM knowledge_gaps WHERE case_id = ? AND lower(item) = lower(?)",
                     (case_id, item)).fetchone():
            return
        c.execute("INSERT INTO knowledge_gaps (module, item, equipment, case_id, created_at)"
                  " VALUES (?, ?, ?, ?, ?)", (module, item, " ".join(equipment.split())[:200], case_id, _now()))


def list_knowledge_gaps(module=None, status=None):
    with connect() as c:
        rows = c.execute("SELECT * FROM knowledge_gaps ORDER BY created_at DESC").fetchall()
    return [dict(r) for r in rows if (module is None or r["module"] == module)
            and (status is None or r["status"] == status)]


def set_knowledge_gap(gap_id, status):
    with connect() as c:
        return c.execute("UPDATE knowledge_gaps SET status = ? WHERE id = ?", (status, gap_id)).rowcount


def component_reviews(module):
    """{comp_id: review row} of one module's component records."""
    with connect() as c:
        rows = c.execute("SELECT * FROM component_reviews WHERE module = ?", (module,)).fetchall()
    return {r["comp_id"]: dict(r) for r in rows}


def set_component_review(module, comp_id, status, content_hash, note=""):
    with connect() as c:
        c.execute("INSERT OR REPLACE INTO component_reviews (module, comp_id, status, content_hash,"
                  " note, at) VALUES (?, ?, ?, ?, ?, ?)",
                  (module, comp_id, status, content_hash, note[:500], _now()))


def get_translations(lang, sources):
    """{source text: translation} of the ones already made."""
    if not sources:
        return {}
    with connect() as c:
        rows = c.execute(f"SELECT source, text FROM translations WHERE lang = ? AND source IN"
                         f" ({', '.join('?' for _ in sources)})", (lang, *sources)).fetchall()
    return {r["source"]: r["text"] for r in rows}


def save_translations(lang, pairs):
    with connect() as c:
        c.executemany("INSERT OR REPLACE INTO translations (lang, source, text) VALUES (?, ?, ?)",
                      [(lang, s, t) for s, t in pairs.items()])


# ---------- Machines (units): a generator's Product Number and its record (G2) ----------

def unit_key(unit_id):
    """' p-012 ' and 'P-012' are the same Product Number."""
    return " ".join((unit_id or "").split()).upper()


def _unit(row):
    if not row:
        return None
    d = dict(row)
    d["record"] = json.loads(d["record"] or "{}")
    return d


def get_unit(module, unit_id):
    with connect() as c:
        return _unit(c.execute("SELECT * FROM units WHERE module = ? AND unit_id = ?",
                               (module, unit_key(unit_id))).fetchone())


def list_units(module, project=""):
    """The machines of a module (of one project, if given), newest first, with their case count."""
    with connect() as c:
        rows = c.execute(
            "SELECT units.*, (SELECT COUNT(*) FROM cases WHERE cases.module = units.module"
            " AND cases.unit_id = units.unit_id) AS cases FROM units WHERE module = ?"
            " ORDER BY updated_at DESC", (module,)).fetchall()
    key = project_key(project)
    return [_unit(r) | {"cases": r["cases"]} for r in rows if not key or project_key(r["project"]) == key]


def save_unit(module, unit_id, project="", name="", values=None, source="form"):
    """Create a machine or update it. values {field: text}: an empty text clears the field.
    Every field remembers where it came from ("form", or "technician" when the AI recorded what
    the technician said) and when. Returns the unit."""
    uid = unit_key(unit_id)
    now = _now()
    old = get_unit(module, uid)
    record = dict(old["record"]) if old else {}
    for field, value in (values or {}).items():
        value = " ".join(str(value or "").split())[:200]
        if value:
            record[field] = {"value": value, "source": source, "at": now}
        else:
            record.pop(field, None)
    with connect() as c:
        if old:
            c.execute("UPDATE units SET project = ?, name = ?, record = ?, updated_at = ?"
                      " WHERE module = ? AND unit_id = ?",
                      (" ".join((project or old["project"]).split())[:200], (name or old["name"])[:100],
                       json.dumps(record, ensure_ascii=False), now, module, uid))
        else:
            c.execute("INSERT INTO units (module, unit_id, project, name, record, created_at, updated_at)"
                      " VALUES (?, ?, ?, ?, ?, ?, ?)",
                      (module, uid, " ".join((project or "").split())[:200], (name or "")[:100],
                       json.dumps(record, ensure_ascii=False), now, now))
    return get_unit(module, uid)


def unit_cases(module, unit_id, exclude_case_id=None, limit=5):
    """The newest earlier cases of one machine, with their feedback."""
    with connect() as c:
        rows = c.execute(
            "SELECT cases.*, feedback.fixed, feedback.real_cause FROM cases"
            " LEFT JOIN feedback ON feedback.case_id = cases.id"
            " WHERE cases.module = ? AND cases.unit_id = ? AND cases.id != ?"
            " ORDER BY cases.created_at DESC LIMIT ?",
            (module, unit_key(unit_id), exclude_case_id or "", limit)).fetchall()
    return [dict(r) for r in rows]


def project_key(name):
    """'  Gulshan   tower ' and 'gulshan tower' are the same project."""
    return " ".join((name or "").split()).lower()


def list_projects(module=None, user_id=None):
    """Every project name used so far: [{"name", "cases", "mine", "last"}], most recent first. With
    a module, only that module's projects and case counts (a lift project is not a generator one).
    "mine": how many of the cases this user can open (all, without a user_id: an admin)."""
    with connect() as c:
        rows = c.execute("SELECT site, created_at, user_id FROM cases WHERE TRIM(COALESCE(site, '')) != ''"
                         " AND (? IS NULL OR module = ?) ORDER BY created_at DESC",
                         (module, module)).fetchall()
    out = {}
    for r in rows:
        p = out.setdefault(project_key(r["site"]), {"name": " ".join(r["site"].split()),
                                                    "cases": 0, "mine": 0, "last": r["created_at"]})
        p["cases"] += 1
        p["mine"] += user_id is None or r["user_id"] == user_id
    return list(out.values())


def project_cases(site, exclude_case_id=None, limit=5, module=None):
    """The newest earlier cases of the same project (of one module, if given), with their
    feedback."""
    key = project_key(site)
    if not key:
        return []
    with connect() as c:
        rows = c.execute(
            "SELECT cases.*, feedback.fixed, feedback.real_cause FROM cases"
            " LEFT JOIN feedback ON feedback.case_id = cases.id ORDER BY cases.created_at DESC"
        ).fetchall()
    return [dict(r) for r in rows
            if project_key(r["site"]) == key and r["id"] != exclude_case_id
            and (module is None or r["module"] == module)][:limit]


def list_cases_brief(project="", limit=200, module=None, user_id=None):
    """Cases for the history screen, newest first (optionally one project, one module): date,
    project, equipment, open or finished, solved?, fault code, first message, number of messages.
    With a user_id only that user's cases."""
    key = project_key(project)
    with connect() as c:
        rows = c.execute(
            """
            SELECT cases.id, cases.created_at, cases.site, cases.equipment_name, cases.status,
                   cases.module, cases.unit_id, cases.technician, cases.user_id,
                   feedback.fixed, case_state.fault_code,
                   (SELECT display_text FROM messages m WHERE m.case_id = cases.id AND m.role = 'user'
                      AND m.hidden = 0 AND m.local = 0 ORDER BY m.id LIMIT 1) AS first_message,
                   (SELECT COUNT(*) FROM messages m WHERE m.case_id = cases.id AND m.hidden = 0)
                      AS message_count
            FROM cases LEFT JOIN feedback ON feedback.case_id = cases.id
                       LEFT JOIN case_state ON case_state.case_id = cases.id
            ORDER BY cases.created_at DESC
            """).fetchall()
    out = [dict(r) for r in rows if (not key or project_key(r["site"]) == key)
           and (module is None or r["module"] == module)
           and (user_id is None or r["user_id"] == user_id)]
    return out[:limit]


def get_case(case_id):
    with connect() as c:
        row = c.execute("SELECT * FROM cases WHERE id = ?", (case_id,)).fetchone()
    return dict(row) if row else None


def add_message(case_id, role, api_content, display_text, citations=None,
                photo_count=0, model=None, usage=None, hidden=False, local=False, meta=None) -> int:
    """Store one message and return its id.

    role: 'user' | 'assistant' | 'system' (the app's state note for the AI, always hidden).
    hidden: sent to the AI, not shown. local: shown, never sent to the AI.
    """
    with connect() as c:
        cur = c.execute(
            "INSERT INTO messages (case_id, created_at, role, api_content, display_text,"
            " citations, photo_count, model, usage, hidden, local, meta)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (case_id, _now(), role, json.dumps(api_content, ensure_ascii=False), display_text,
             json.dumps(citations or [], ensure_ascii=False), photo_count, model,
             json.dumps(usage) if usage else None, int(hidden), int(local),
             json.dumps(meta, ensure_ascii=False) if meta else None),
        )
        return cur.lastrowid


def get_messages(case_id):
    with connect() as c:
        rows = c.execute(
            "SELECT * FROM messages WHERE case_id = ? ORDER BY id", (case_id,)
        ).fetchall()
    out = []
    for r in rows:
        d = dict(r)
        d["api_content"] = json.loads(d["api_content"])
        d["citations"] = json.loads(d["citations"] or "[]")
        d["meta"] = json.loads(d["meta"]) if d.get("meta") else {}
        out.append(d)
    return out


def close_case(case_id, summary):
    with connect() as c:
        c.execute(
            "UPDATE cases SET status = 'closed', summary = ?, closed_at = ? WHERE id = ?",
            (summary, _now(), case_id),
        )


def save_summary(case_id, summary):
    """The summary of a case that was closed at once (Problem Solved), unless it was opened again."""
    with connect() as c:
        c.execute("UPDATE cases SET summary = ? WHERE id = ? AND status = 'closed'", (summary, case_id))


def reopen_case(case_id):
    """Back to the diagnosis after "finish case": the case is open again; the next finish writes a
    new summary (the old one no longer covers the whole case)."""
    with connect() as c:
        c.execute("UPDATE cases SET status = 'open', summary = NULL, closed_at = NULL WHERE id = ?",
                  (case_id,))


def save_feedback(case_id, fixed, real_cause, bad_advice, bad_advice_details, comments,
                  status="", verified="", rating=0):
    with connect() as c:
        c.execute(
            "INSERT OR REPLACE INTO feedback (case_id, created_at, fixed, real_cause, bad_advice,"
            " bad_advice_details, comments, status, verified, rating) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (case_id, _now(), fixed, real_cause, bad_advice, bad_advice_details, comments, status,
             verified, rating),
        )


def get_feedback(case_id):
    with connect() as c:
        row = c.execute("SELECT * FROM feedback WHERE case_id = ?", (case_id,)).fetchone()
    return dict(row) if row else None


def list_cases_with_feedback():
    with connect() as c:
        rows = c.execute(
            """
            SELECT cases.*, feedback.fixed, feedback.real_cause, feedback.bad_advice,
                   feedback.bad_advice_details, feedback.comments, feedback.rating,
                   (SELECT COUNT(*) FROM messages m WHERE m.case_id = cases.id AND m.hidden = 0)
                       AS message_count
            FROM cases LEFT JOIN feedback ON feedback.case_id = cases.id
            ORDER BY cases.created_at DESC
            """
        ).fetchall()
    return [dict(r) for r in rows]


def get_workflow(kind, version):
    with connect() as c:
        row = c.execute("SELECT * FROM workflows WHERE kind = ? AND version = ?",
                        (kind, version)).fetchone()
    return dict(row) if row else None


def add_workflow(kind, version, title, body, source):
    with connect() as c:
        c.execute(
            "INSERT INTO workflows (kind, version, title, body, source, created_at)"
            " VALUES (?, ?, ?, ?, ?, ?)",
            (kind, version, title, body, source, _now()),
        )


def list_workflows():
    with connect() as c:
        rows = c.execute("SELECT * FROM workflows ORDER BY kind, version DESC").fetchall()
    return [dict(r) for r in rows]


def active_workflow(kind):
    with connect() as c:
        row = c.execute("SELECT * FROM workflows WHERE kind = ? AND active = 1", (kind,)).fetchone()
    return dict(row) if row else None


def activate_workflow(workflow_id):
    """Make one version the active one of its kind (also how an old version is restored)."""
    with connect() as c:
        row = c.execute("SELECT kind FROM workflows WHERE id = ?", (workflow_id,)).fetchone()
        if not row:
            return False
        c.execute("UPDATE workflows SET active = (id = ?) WHERE kind = ?", (workflow_id, row["kind"]))
    return True


# ---------- Case state, evidence and saved trees (version 2, Module 1) ----------

_STATE_JSON = ("versions", "tree", "current", "queue", "answers")


def get_state(case_id):
    with connect() as c:
        row = c.execute("SELECT * FROM case_state WHERE case_id = ?", (case_id,)).fetchone()
    if not row:
        return None
    d = dict(row)
    for k in _STATE_JSON:
        d[k] = json.loads(d[k]) if d[k] else None
    return d


def save_state(state):
    """Insert or replace the whole state of one case."""
    d = dict(state, updated_at=_now())
    for k in _STATE_JSON:
        d[k] = json.dumps(d[k], ensure_ascii=False) if d[k] is not None else None
    cols = ("case_id", "versions", "workflow", "stage", "fault_code", "concept_id", "tree_id",
            "tree", "current", "queue", "answers", "opening_used", "mode", "updated_at")
    with connect() as c:
        c.execute(f"INSERT OR REPLACE INTO case_state ({', '.join(cols)})"
                  f" VALUES ({', '.join('?' for _ in cols)})", [d.get(k) for k in cols])


def add_evidence(case_id, stage, kind, text):
    with connect() as c:
        c.execute("INSERT INTO evidence (case_id, created_at, stage, kind, text) VALUES (?, ?, ?, ?, ?)",
                  (case_id, _now(), stage, kind, text))


def list_evidence(case_id):
    with connect() as c:
        rows = c.execute("SELECT * FROM evidence WHERE case_id = ? ORDER BY id", (case_id,)).fetchall()
    return [dict(r) for r in rows]


def _tree(row):
    if not row:
        return None
    d = dict(row)
    d["causes"], d["opening"] = json.loads(d["causes"]), json.loads(d["opening"])
    return d


def has_tree(concept_id):
    """Is there any saved tree version for this fault (active or switched off)?"""
    with connect() as c:
        return c.execute("SELECT 1 FROM trees WHERE concept_id = ? LIMIT 1", (concept_id,)).fetchone() is not None


def newest_tree(concept_id):
    """The newest saved tree version for a fault, active or switched off, or None."""
    with connect() as c:
        return _tree(c.execute("SELECT * FROM trees WHERE concept_id = ? ORDER BY version DESC LIMIT 1",
                               (concept_id,)).fetchone())


def active_tree(concept_id):
    """The newest active saved tree for a shared fault name, or None."""
    with connect() as c:
        row = c.execute("SELECT * FROM trees WHERE concept_id = ? AND active = 1"
                        " ORDER BY version DESC LIMIT 1", (concept_id,)).fetchone()
    return _tree(row)


def get_tree(tree_id):
    with connect() as c:
        return _tree(c.execute("SELECT * FROM trees WHERE id = ?", (tree_id,)).fetchone())


def add_tree(concept_id, equipment_id, source, causes, opening, case_id, title="", lang="bn"):
    """Save a new tree version and return its id (None if another case saved one just now)."""
    with connect() as c:
        version = c.execute("SELECT COALESCE(MAX(version), 0) + 1 FROM trees WHERE concept_id = ?",
                            (concept_id,)).fetchone()[0]
        if not title:  # keep the name of the earlier versions
            row = c.execute("SELECT title FROM trees WHERE concept_id = ? AND title != '' LIMIT 1",
                            (concept_id,)).fetchone()
            title = row["title"] if row else ""
        try:
            cur = c.execute(
                "INSERT INTO trees (concept_id, version, equipment_id, source, causes, opening,"
                " case_id, created_at, title, lang) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (concept_id, version, equipment_id, source, json.dumps(causes, ensure_ascii=False),
                 json.dumps(opening, ensure_ascii=False), case_id, _now(), title, lang))
        except sqlite3.IntegrityError:
            return None
        return cur.lastrowid


def save_experience(row):
    """Insert or update the experience row of one case (the client's 'check existing records,
    then insert or update')."""
    d = dict(row, updated_at=_now(), causes=json.dumps(row["causes"], ensure_ascii=False))
    d.setdefault("module", "lift")
    cols = ("case_id", "concept_id", "equipment_id", "fault_code", "tree_id", "causes", "fix",
            "result", "real_cause", "real_cause_id", "updated_at", "module")
    with connect() as c:
        c.execute(f"INSERT OR REPLACE INTO experience ({', '.join(cols)})"
                  f" VALUES ({', '.join('?' for _ in cols)})", [d.get(k, "") for k in cols])


def get_experience(case_id):
    with connect() as c:
        row = c.execute("SELECT * FROM experience WHERE case_id = ?", (case_id,)).fetchone()
    if not row:
        return None
    d = dict(row)
    d["causes"] = json.loads(d["causes"])
    return d


def list_experience(concept_id=None, module=None):
    """Finished cases of one fault (concept ids are unique per module), or of one module."""
    with connect() as c:
        if concept_id:
            rows = c.execute("SELECT * FROM experience WHERE concept_id = ? ORDER BY updated_at DESC",
                             (concept_id,)).fetchall()
        elif module:
            rows = c.execute("SELECT * FROM experience WHERE module = ? ORDER BY updated_at DESC",
                             (module,)).fetchall()
        else:
            rows = c.execute("SELECT * FROM experience ORDER BY updated_at DESC").fetchall()
    out = []
    for r in rows:
        d = dict(r)
        d["causes"] = json.loads(d["causes"])
        out.append(d)
    return out


def list_trees():
    """Every saved tree version with how often cases started from it and were solved."""
    with connect() as c:
        rows = c.execute(
            """
            SELECT trees.*,
              (SELECT COUNT(*) FROM case_state s WHERE s.tree_id = trees.id) AS uses,
              (SELECT COUNT(*) FROM case_state s JOIN feedback f ON f.case_id = s.case_id
                 WHERE s.tree_id = trees.id AND f.fixed = 'yes') AS solved
            FROM trees ORDER BY concept_id, version DESC
            """).fetchall()
    return [_tree(r) | {"uses": r["uses"], "solved": r["solved"]} for r in rows]


def set_tree_active(tree_id, active):
    """Switch a saved tree version off (a bad learned tree) or on again. Nothing is deleted."""
    with connect() as c:
        return c.execute("UPDATE trees SET active = ? WHERE id = ?", (int(active), tree_id)).rowcount


def problem_names(prefix="p-"):
    """{concept_id: title} of the saved trees for problems without a fault code, of one module
    ("p-..." ids for lifts, "generator:p-..." for generators: modules.problem_prefix)."""
    with connect() as c:
        rows = c.execute("SELECT concept_id, MAX(title) AS title FROM trees WHERE"
                         " substr(concept_id, 1, ?) = ? AND active = 1 GROUP BY concept_id"
                         " ORDER BY concept_id", (len(prefix), prefix)).fetchall()
    return {r["concept_id"]: r["title"] for r in rows}


def save_knowledge(kind, subject, problem, check_how, solution, source, equipment_id="",
                   module="lift"):
    """Insert a knowledge row, or update the one with the same kind, subject and problem
    (the client's rule: check existing records, then insert or update)."""
    now = _now()
    with connect() as c:
        c.execute(
            "INSERT INTO knowledge (kind, subject, problem, check_how, solution, equipment_id, source,"
            " created_at, updated_at, module) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)"
            " ON CONFLICT (kind, subject, problem, equipment_id) DO UPDATE SET"
            " check_how = excluded.check_how, solution = excluded.solution,"
            " source = excluded.source, updated_at = excluded.updated_at",
            (kind, subject.strip(), problem.strip(), check_how.strip(), solution.strip(),
             equipment_id, source, now, now, module))


def forget_knowledge(source):
    """Remove what one case taught, before the same case teaches it again."""
    with connect() as c:
        c.execute("DELETE FROM knowledge WHERE source = ?", (source,))


def drop_old_manual_knowledge(source, equipment_id, keep):
    """Remove a manual's rows that its corrected list no longer has. keep: {(kind, subject, problem)}.
    Rows learned from cases have another source and always stay."""
    with connect() as c:
        for r in c.execute("SELECT id, kind, subject, problem FROM knowledge WHERE source = ? AND equipment_id = ?",
                           (source, equipment_id)).fetchall():
            if (r["kind"], r["subject"], r["problem"]) not in keep:
                c.execute("DELETE FROM knowledge WHERE id = ?", (r["id"],))


def list_knowledge(kind=None, module=None):
    with connect() as c:
        rows = (c.execute("SELECT * FROM knowledge WHERE kind = ? ORDER BY subject", (kind,)) if kind
                else c.execute("SELECT * FROM knowledge ORDER BY kind, subject")).fetchall()
    return [dict(r) for r in rows if module is None or r["module"] == module]


def backup_to(path):
    """Consistent copy of the whole database file (safe while the app is running)."""
    with connect() as c:
        dest = sqlite3.connect(path)
        try:
            c.backup(dest)
        finally:
            dest.close()
