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
                api_content TEXT NOT NULL,   -- exact content blocks sent to / received from Claude (JSON)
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
            """
        )
        # Databases made before the 'hidden' column existed: add it.
        cols = [r["name"] for r in c.execute("PRAGMA table_info(messages)")]
        if "hidden" not in cols:
            c.execute("ALTER TABLE messages ADD COLUMN hidden INTEGER NOT NULL DEFAULT 0")


def create_case(equipment_id, equipment_name, site, technician) -> str:
    case_id = uuid.uuid4().hex[:12]
    with connect() as c:
        c.execute(
            "INSERT INTO cases (id, created_at, equipment_id, equipment_name, site, technician)"
            " VALUES (?, ?, ?, ?, ?, ?)",
            (case_id, _now(), equipment_id, equipment_name, site, technician),
        )
    return case_id


def get_case(case_id):
    with connect() as c:
        row = c.execute("SELECT * FROM cases WHERE id = ?", (case_id,)).fetchone()
    return dict(row) if row else None


def add_message(case_id, role, api_content, display_text, citations=None,
                photo_count=0, model=None, usage=None, hidden=False):
    with connect() as c:
        c.execute(
            "INSERT INTO messages (case_id, created_at, role, api_content, display_text,"
            " citations, photo_count, model, usage, hidden) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (case_id, _now(), role, json.dumps(api_content, ensure_ascii=False), display_text,
             json.dumps(citations or [], ensure_ascii=False), photo_count, model,
             json.dumps(usage) if usage else None, int(hidden)),
        )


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
        out.append(d)
    return out


def close_case(case_id, summary):
    with connect() as c:
        c.execute(
            "UPDATE cases SET status = 'closed', summary = ?, closed_at = ? WHERE id = ?",
            (summary, _now(), case_id),
        )


def save_feedback(case_id, fixed, real_cause, bad_advice, bad_advice_details, comments):
    with connect() as c:
        c.execute(
            "INSERT OR REPLACE INTO feedback (case_id, created_at, fixed, real_cause, bad_advice,"
            " bad_advice_details, comments) VALUES (?, ?, ?, ?, ?, ?, ?)",
            (case_id, _now(), fixed, real_cause, bad_advice, bad_advice_details, comments),
        )


def list_cases_with_feedback():
    with connect() as c:
        rows = c.execute(
            """
            SELECT cases.*, feedback.fixed, feedback.real_cause, feedback.bad_advice,
                   feedback.bad_advice_details, feedback.comments,
                   (SELECT COUNT(*) FROM messages m WHERE m.case_id = cases.id AND m.hidden = 0)
                       AS message_count
            FROM cases LEFT JOIN feedback ON feedback.case_id = cases.id
            ORDER BY cases.created_at DESC
            """
        ).fetchall()
    return [dict(r) for r in rows]
