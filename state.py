"""SQLite table that remembers which files have been handled, so a run never repeats work."""
import sqlite3
from datetime import datetime
from config import DB_PATH

SCHEMA = """
CREATE TABLE IF NOT EXISTS files (
    file_key      TEXT PRIMARY KEY,
    course_id     INTEGER,
    status        TEXT,      -- 'done' or 'skipped'
    lecture_no    INTEGER,
    lecture_title TEXT,
    note_dir      TEXT,
    reason        TEXT,
    updated_at    TEXT
);
CREATE TABLE IF NOT EXISTS courses (
    course_id INTEGER PRIMARY KEY,
    shortname TEXT,
    fullname  TEXT
);
"""


def connect():
    db = sqlite3.connect(DB_PATH)
    db.row_factory = sqlite3.Row
    db.executescript(SCHEMA)
    return db


def handled_keys(db, course_id):
    rows = db.execute("SELECT file_key FROM files WHERE course_id = ?", (course_id,))
    return {r["file_key"] for r in rows}


def lectures(db, course_id):
    rows = db.execute(
        "SELECT lecture_no, lecture_title FROM files "
        "WHERE course_id = ? AND status = 'done' ORDER BY lecture_no",
        (course_id,),
    )
    return [dict(r) for r in rows]


def mark_done(db, file_key, course_id, lecture_no, title, note_dir):
    db.execute(
        "INSERT OR REPLACE INTO files VALUES (?, ?, 'done', ?, ?, ?, NULL, ?)",
        (file_key, course_id, lecture_no, title, str(note_dir), _now()),
    )
    db.commit()


def mark_skipped(db, file_key, course_id, reason):
    db.execute(
        "INSERT OR REPLACE INTO files VALUES (?, ?, 'skipped', NULL, NULL, NULL, ?, ?)",
        (file_key, course_id, reason, _now()),
    )
    db.commit()


def save_course(db, course):
    db.execute(
        "INSERT OR REPLACE INTO courses VALUES (?, ?, ?)",
        (course["id"], course["shortname"], course["fullname"]),
    )
    db.commit()


def _now():
    return datetime.now().isoformat(timespec="seconds")
