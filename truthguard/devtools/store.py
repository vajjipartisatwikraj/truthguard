"""Trace storage for Dev Mode: its own SQLite file (data/dev_traces.db), never the product databases."""
from __future__ import annotations

import json
import sqlite3
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

from .legacy import upgrade_steps

SCHEMA = """
CREATE TABLE IF NOT EXISTS runs(
  id TEXT PRIMARY KEY, kind TEXT NOT NULL, ref TEXT NOT NULL, title TEXT NOT NULL, status TEXT NOT NULL,
  summary_json TEXT, started_at TEXT NOT NULL, updated_at TEXT NOT NULL, UNIQUE(kind, ref));
CREATE TABLE IF NOT EXISTS steps(
  run_id TEXT NOT NULL, idx INTEGER NOT NULL, key TEXT NOT NULL, title TEXT NOT NULL, status TEXT NOT NULL,
  duration_ms REAL, detail_json TEXT, at TEXT NOT NULL, PRIMARY KEY(run_id, idx));
CREATE INDEX IF NOT EXISTS idx_runs_time ON runs(updated_at);
"""


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


class TraceStore:
    def __init__(self, path: Path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self._conn() as c:
            c.executescript(SCHEMA)

    @contextmanager
    def _conn(self):
        c = sqlite3.connect(str(self.path), timeout=10)
        c.row_factory = sqlite3.Row
        try:
            yield c
            c.commit()
        finally:
            c.close()

    def record(self, kind: str, ref: str, title: str, steps: list, status: str, summary: Optional[dict]) -> str:
        with self._conn() as c:
            row = c.execute("SELECT id FROM runs WHERE kind=? AND ref=?", (kind, ref)).fetchone()
            ts = _now()
            if row:
                rid = row["id"]
                c.execute("UPDATE runs SET status=?, updated_at=?, summary_json=COALESCE(?, summary_json) WHERE id=?",
                          (status, ts, json.dumps(summary, default=str) if summary else None, rid))
            else:
                rid = uuid.uuid4().hex[:12]
                c.execute("INSERT INTO runs(id,kind,ref,title,status,summary_json,started_at,updated_at) VALUES (?,?,?,?,?,?,?,?)",
                          (rid, kind, ref, title[:200], status, json.dumps(summary, default=str) if summary else None, ts, ts))
            n = c.execute("SELECT COALESCE(MAX(idx)+1, 0) FROM steps WHERE run_id=?", (rid,)).fetchone()[0]
            for i, s in enumerate(steps):
                c.execute("INSERT INTO steps(run_id,idx,key,title,status,duration_ms,detail_json,at) VALUES (?,?,?,?,?,?,?,?)",
                          (rid, n + i, s["key"], s["title"], s["status"], s.get("duration_ms"), json.dumps(s.get("detail") or {}, default=str), ts))
        return rid

    def list(self, kind: Optional[str], limit: int) -> list:
        sql = ("SELECT r.*, (SELECT COUNT(*) FROM steps s WHERE s.run_id=r.id) AS step_count, "
               "(SELECT COALESCE(SUM(duration_ms),0) FROM steps s WHERE s.run_id=r.id) AS total_ms FROM runs r")
        args: list = []
        if kind:
            sql += " WHERE r.kind=?"
            args.append(kind)
        with self._conn() as c:
            rows = c.execute(sql + " ORDER BY r.updated_at DESC LIMIT ?", args + [limit]).fetchall()
        return [self._run(r) for r in rows]

    def get(self, rid: str) -> Optional[dict]:
        with self._conn() as c:
            r = c.execute("SELECT * FROM runs WHERE id=?", (rid,)).fetchone()
            if not r:
                return None
            steps = c.execute("SELECT * FROM steps WHERE run_id=? ORDER BY idx", (rid,)).fetchall()
        out = self._run(r)
        out["steps"] = upgrade_steps([dict(idx=s["idx"], key=s["key"], title=s["title"], status=s["status"], duration_ms=s["duration_ms"],
                             detail=json.loads(s["detail_json"] or "{}"), at=s["at"]) for s in steps])
        return out

    def counts(self) -> dict:
        with self._conn() as c:
            return {r["kind"]: r["n"] for r in c.execute("SELECT kind, COUNT(*) AS n FROM runs GROUP BY kind")}

    @staticmethod
    def _run(r) -> dict:
        d = dict(r)
        d["summary"] = json.loads(d.pop("summary_json") or "null")
        return d
