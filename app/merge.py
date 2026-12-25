"""Merge another MAD AI database into this one (the client's test data: Nahid, 15 Dec).

The client tests the app on their own laptop. Their "Export data" zip holds a copy of their
database; merge_file() adds everything it learned to this database, so their cases, problem trees,
experience and records are not lost when a new version is installed:

- cases with their whole chat, evidence, state, feedback and experience (a case continued on their
  side after an earlier merge replaces the older copy here);
- problem trees: a version that is the same here is reused; a new or different one is added as the
  next version of that fault's tree, so nothing here is overwritten;
- knowledge rows, generator records (per field, the newer value wins), service log, missing
  information, new checking methods, reviews (the newer decision wins), translations.

The manuals an admin uploaded there come along too when the database lies in its data folder (an export
zip has none).

User accounts are never merged (and are not in the export). A case belongs to the account with the
same email address here (a database from a folder on this computer knows them); without one it belongs
to nobody and only admins see it. Merging again after that person has an account here gives it to them.

The database here is copied to data/backups/ first. Merging the same file twice changes nothing.
"""

import json
import shutil
import sqlite3
import tempfile
import zipfile
from datetime import datetime, timezone
from pathlib import Path

from . import config, db, manuals, uploads


def _rows(conn, sql, args=()):
    conn.row_factory = sqlite3.Row
    return [dict(r) for r in conn.execute(sql, args).fetchall()]


def _insert(conn, table, row):
    cols = list(row)
    cur = conn.execute(f"INSERT INTO {table} ({', '.join(cols)}) VALUES ({', '.join('?' for _ in cols)})",
                       [row[c] for c in cols])
    return cur.lastrowid


def _same_tree(a, b):
    return json.loads(a["causes"]) == json.loads(b["causes"]) and json.loads(a["opening"]) == json.loads(b["opening"])


def _upgrade_copy(path):
    """Bring an older database copy to this version's tables (the same steps as start-up)."""
    old_path, old_dir = config.DB_PATH, config.DATA_DIR
    config.DB_PATH, config.DATA_DIR = Path(path), Path(path).parent
    try:
        db.init()
    finally:
        config.DB_PATH, config.DATA_DIR = old_path, old_dir


def merge_database(src_path):
    """Merge the database at src_path into this one. Returns {what: count}."""
    tmp = Path(tempfile.mkdtemp()) / "incoming.sqlite3"
    old, copy = sqlite3.connect(Path(src_path).resolve().as_uri() + "?mode=ro", uri=True), sqlite3.connect(tmp)
    try:
        old.backup(copy)  # complete also when that MAD AI is open or was not closed properly
    finally:
        old.close()
        copy.close()
    _upgrade_copy(tmp)
    backup_dir = config.DATA_DIR / "backups"
    backup_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S-%f")
    db.backup_to(backup_dir / f"before-merge-{stamp}.sqlite3")

    src = sqlite3.connect(tmp)
    dst = sqlite3.connect(config.DB_PATH)
    n = {k: 0 for k in ("cases new", "cases updated", "tree versions added", "knowledge rows",
                        "generators", "services", "missing information", "new methods", "reviews",
                        "translations")}
    try:
        # 1. Problem trees: reuse the same version, add a new or different one as the next version.
        tree_map = {}
        for t in _rows(src, "SELECT * FROM trees ORDER BY concept_id, version"):
            here = _rows(dst, "SELECT * FROM trees WHERE concept_id = ? ORDER BY version", (t["concept_id"],))
            same = next((h for h in here if _same_tree(h, t)), None)
            if same:
                tree_map[t["id"]] = same["id"]
                continue
            row = {k: v for k, v in t.items() if k != "id"}
            row["version"] = max((h["version"] for h in here), default=0) + 1
            tree_map[t["id"]] = _insert(dst, "trees", row)
            n["tree versions added"] += 1

        # 2. Cases with everything that belongs to them. owner: their user number -> ours.
        here = {login: i for i, login in dst.execute("SELECT id, login FROM users")}
        owner = {i: here.get(login) for i, login in src.execute("SELECT id, login FROM users")}
        for c in _rows(src, "SELECT * FROM cases"):
            last_src = (src.execute("SELECT MAX(created_at) FROM messages WHERE case_id = ?", (c["id"],))
                        .fetchone()[0] or c["created_at"])
            exists = dst.execute("SELECT user_id FROM cases WHERE id = ?", (c["id"],)).fetchone()
            # User numbers of another computer mean other people here: keep our own owner, or none.
            c["user_id"] = (exists[0] if exists else None) or owner.get(c["user_id"])
            if exists:
                dst.execute("UPDATE cases SET user_id = ? WHERE id = ?", (c["user_id"], c["id"]))
                last_dst = (dst.execute("SELECT MAX(created_at) FROM messages WHERE case_id = ?", (c["id"],))
                            .fetchone()[0] or "")
                if last_src <= last_dst and not _newer_feedback(src, dst, c["id"]):
                    continue  # merged before and not continued since
                # (old 👍/👎 ratings point at message numbers that change: left as they are)
                for table in ("messages", "evidence", "case_state", "feedback", "experience"):
                    dst.execute(f"DELETE FROM {table} WHERE case_id = ?", (c["id"],))
                dst.execute("DELETE FROM cases WHERE id = ?", (c["id"],))
                n["cases updated"] += 1
            else:
                n["cases new"] += 1
            _insert(dst, "cases", c)
            for m in _rows(src, "SELECT * FROM messages WHERE case_id = ? ORDER BY id", (c["id"],)):
                _insert(dst, "messages", {k: v for k, v in m.items() if k != "id"})
            for e in _rows(src, "SELECT * FROM evidence WHERE case_id = ? ORDER BY id", (c["id"],)):
                _insert(dst, "evidence", {k: v for k, v in e.items() if k != "id"})
            for table in ("case_state", "feedback", "experience"):
                for r in _rows(src, f"SELECT * FROM {table} WHERE case_id = ?", (c["id"],)):
                    if r.get("tree_id") is not None:
                        r["tree_id"] = tree_map.get(r["tree_id"])
                    _insert(dst, table, r)

        # 3. Knowledge rows: insert, or keep the newer of the two.
        for r in _rows(src, "SELECT * FROM knowledge"):
            if r["source"].startswith("manual:") and not manuals.folder(r["equipment_id"]):
                continue  # a manual that is not here (those that are here load their own rows)
            key = (r["kind"], r["subject"], r["problem"], r["equipment_id"])
            here = _rows(dst, "SELECT * FROM knowledge WHERE kind = ? AND subject = ? AND problem = ?"
                              " AND equipment_id = ?", key)
            same = here and all(here[0][k] == r[k] for k in ("check_how", "solution", "source", "module"))
            if here and (same or here[0]["updated_at"] >= r["updated_at"]):
                continue  # the same row, or the one here is newer
            if here:
                dst.execute("DELETE FROM knowledge WHERE id = ?", (here[0]["id"],))
            _insert(dst, "knowledge", {k: v for k, v in r.items() if k != "id"})
            n["knowledge rows"] += 1

        # 4. Generators (units): field by field, the newer value wins.
        for u in _rows(src, "SELECT * FROM units"):
            here = _rows(dst, "SELECT * FROM units WHERE module = ? AND unit_id = ?", (u["module"], u["unit_id"]))
            if not here:
                _insert(dst, "units", u)
                n["generators"] += 1
                continue
            mine, theirs = json.loads(here[0]["record"] or "{}"), json.loads(u["record"] or "{}")
            merged = dict(mine)
            for k, v in theirs.items():
                if k not in mine or (v.get("at") or "") > (mine[k].get("at") or ""):
                    merged[k] = v
            if merged != mine:
                dst.execute("UPDATE units SET record = ?, project = COALESCE(NULLIF(project, ''), ?),"
                            " name = COALESCE(NULLIF(name, ''), ?), updated_at = ? WHERE module = ? AND unit_id = ?",
                            (json.dumps(merged, ensure_ascii=False), u["project"], u["name"],
                             max(here[0]["updated_at"], u["updated_at"]), u["module"], u["unit_id"]))
                n["generators"] += 1

        # 5. Lists that only grow: added when not there yet.
        for table, key, counter in (("service_log", ("module", "unit_id", "date", "hours", "tasks", "notes"), "services"),
                                    ("knowledge_gaps", ("case_id", "item"), "missing information"),
                                    ("field_findings", ("case_id", "text"), "new methods")):
            for r in _rows(src, f"SELECT * FROM {table}"):
                where = " AND ".join(f"{k} IS ?" for k in key)
                if dst.execute(f"SELECT 1 FROM {table} WHERE {where}", [r[k] for k in key]).fetchone():
                    continue
                _insert(dst, table, {k: v for k, v in r.items() if k != "id"})
                n[counter] += 1

        # 6. Reviews: the newer decision wins. Translations: added when missing.
        for r in _rows(src, "SELECT * FROM component_reviews"):
            here = _rows(dst, "SELECT * FROM component_reviews WHERE module = ? AND comp_id = ?",
                         (r["module"], r["comp_id"]))
            if not here or r["at"] > here[0]["at"]:
                dst.execute("INSERT OR REPLACE INTO component_reviews (module, comp_id, status, content_hash,"
                            " note, at) VALUES (?, ?, ?, ?, ?, ?)",
                            (r["module"], r["comp_id"], r["status"], r["content_hash"], r["note"], r["at"]))
                n["reviews"] += 1
        for r in _rows(src, "SELECT * FROM translations"):
            n["translations"] += dst.execute("INSERT OR IGNORE INTO translations (lang, source, text)"
                                             " VALUES (?, ?, ?)", (r["lang"], r["source"], r["text"])).rowcount
        dst.commit()
    except Exception:
        dst.rollback()  # all or nothing: a failed merge leaves this database as it was
        raise
    finally:
        src.close()
        dst.close()
        shutil.rmtree(tmp.parent, ignore_errors=True)
    return n


def _newer_feedback(src, dst, case_id):
    a = src.execute("SELECT created_at FROM feedback WHERE case_id = ?", (case_id,)).fetchone()
    b = dst.execute("SELECT created_at FROM feedback WHERE case_id = ?", (case_id,)).fetchone()
    return bool(a) and (not b or a[0] > b[0])


def merge_file(path):
    """Merge an "Export data" zip (or a bare .sqlite3 file). Returns {what: count}."""
    path = Path(path)
    if zipfile.is_zipfile(path):
        tmpdir = Path(tempfile.mkdtemp())
        try:
            with zipfile.ZipFile(path) as z:
                if "mad_ai.sqlite3" not in z.namelist():
                    raise ValueError("This zip has no mad_ai.sqlite3: use the zip from 'Export data'.")
                z.extract("mad_ai.sqlite3", tmpdir)
            return merge_database(tmpdir / "mad_ai.sqlite3")
        finally:
            shutil.rmtree(tmpdir, ignore_errors=True)
    with open(path, "rb") as f:
        if f.read(16) != b"SQLite format 3\x00":
            raise ValueError("Not a MAD AI export zip or database file.")
    folder = path.parent / "manuals"  # the uploaded manuals beside a whole data folder's database
    counts = merge_database(path)
    if folder.exists() and folder.resolve() != manuals.uploads_dir().resolve():
        counts["manuals"] = uploads.bring(folder)
    return counts
