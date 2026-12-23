"""Application database (data/app.db): questions, escalations, trust-config versions, upload jobs.

Separate from the evidence store (data/truthguard.db), which the engine owns. All SQL here is parameterized.
"""
from __future__ import annotations

import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS questions(
  id TEXT PRIMARY KEY, user_id TEXT NOT NULL, text TEXT NOT NULL, region TEXT, status TEXT NOT NULL,
  final_value TEXT, result_json TEXT NOT NULL, passport_hash TEXT, trust_version INTEGER, created_at TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS idx_q_user ON questions(user_id, created_at);
CREATE TABLE IF NOT EXISTS escalations(
  id TEXT PRIMARY KEY, question_id TEXT NOT NULL, source TEXT NOT NULL, reason TEXT NOT NULL, state TEXT NOT NULL,
  assignee TEXT, resolution_value TEXT, resolution_note TEXT, created_by TEXT NOT NULL,
  created_at TEXT NOT NULL, updated_at TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS idx_e_state ON escalations(state, created_at);
CREATE TABLE IF NOT EXISTS trust_config(
  version INTEGER PRIMARY KEY, config_json TEXT NOT NULL, note TEXT, created_by TEXT NOT NULL, created_at TEXT NOT NULL,
  audit_hash TEXT);
CREATE TABLE IF NOT EXISTS upload_jobs(
  id TEXT PRIMARY KEY, filename TEXT NOT NULL, sha256 TEXT NOT NULL, size INTEGER NOT NULL, state TEXT NOT NULL,
  result_json TEXT, error TEXT, created_by TEXT NOT NULL, created_at TEXT NOT NULL, finished_at TEXT);
CREATE TABLE IF NOT EXISTS review_actions(
  review_id INTEGER PRIMARY KEY, state TEXT NOT NULL, note TEXT, acted_by TEXT NOT NULL, acted_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS document_deletions(
  id INTEGER PRIMARY KEY AUTOINCREMENT, doc_uid TEXT NOT NULL, doc_id TEXT, title TEXT, deleted_by TEXT NOT NULL, deleted_at TEXT NOT NULL,
  removed_json TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS document_deletions(
  id INTEGER PRIMARY KEY AUTOINCREMENT, doc_uid TEXT NOT NULL, doc_id TEXT, title TEXT, deleted_by TEXT NOT NULL, deleted_at TEXT NOT NULL,
  removed_json TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS document_deletions(
  id INTEGER PRIMARY KEY AUTOINCREMENT, doc_uid TEXT NOT NULL, doc_id TEXT, title TEXT, deleted_by TEXT NOT NULL, deleted_at TEXT NOT NULL,
  removed_json TEXT NOT NULL);
"""


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class AppDb:
    def __init__(self, path: Path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.conn() as c:
            c.executescript(SCHEMA)

    @contextmanager
    def conn(self):
        c = sqlite3.connect(str(self.path), timeout=10)
        c.row_factory = sqlite3.Row
        try:
            yield c
            c.commit()
        finally:
            c.close()

    def one(self, sql: str, args: tuple = ()):
        with self.conn() as c:
            r = c.execute(sql, args).fetchone()
            return dict(r) if r else None

    def all(self, sql: str, args: tuple = ()) -> list:
        with self.conn() as c:
            return [dict(r) for r in c.execute(sql, args).fetchall()]

    def run(self, sql: str, args: tuple = ()) -> None:
        with self.conn() as c:
            c.execute(sql, args)


@contextmanager
def evidence_db(path: Path):
    """Read-only connection to the evidence store, used by request threads (the engine thread has its own)."""
    c = sqlite3.connect(f"file:{Path(path).as_posix()}?mode=ro", uri=True, timeout=10)
    c.row_factory = sqlite3.Row
    try:
        yield c
    finally:
        c.close()
