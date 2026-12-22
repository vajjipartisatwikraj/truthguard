"""Read-only views: passports and dashboard numbers."""
from __future__ import annotations

import json
from collections import Counter
from pathlib import Path
from typing import Optional

from ...audit import verify_chain
from ..core.database import AppDb, evidence_db
from ..core.errors import not_found
from ..core.settings import Settings
from .engine import EngineService

STATUSES = ("CONSISTENT", "CONFLICT_RESOLVED", "UNRESOLVED", "NOT_COVERED", "NEEDS_CLARIFICATION")


def _verdicts(critic) -> list:
    """Older passports hold a list of verdicts; newer ones hold the claim-level review (rounds, claims)."""
    if isinstance(critic, dict):
        return [r["route"] for r in critic.get("rounds", [])] or [critic.get("outcome", "")]
    return [t["verdict"] for t in (critic or [])]


class PassportService:
    def __init__(self, settings: Settings):
        self.path: Path = settings.passports_path

    def _read(self) -> list:
        if not self.path.exists():
            return []
        return [json.loads(line) for line in self.path.read_text(encoding="utf-8").splitlines() if line.strip()]

    def list(self, status: Optional[str], q: str, limit: int, offset: int) -> dict:
        items = []
        for e in reversed(self._read()):
            r, a = e["resolution"], e["answer"]
            if status and r["status"] != status:
                continue
            if q and q.lower() not in e["question"].lower():
                continue
            items.append(dict(hash=e["hash"], logged_at=e["logged_at"], question=e["question"], status=r["status"], final_value=r["final_value"],
                              rule_applied=r["rule_applied"], trust_config_version=e["config"].get("trust_config_version"),
                              critic_verdicts=_verdicts(e.get("critic")), escalated=a.get("escalated", False)))
        return dict(total=len(items), items=items[offset:offset + limit])

    def get(self, h: str) -> dict:
        for e in self._read():
            if e["hash"] == h:
                return e
        raise not_found("Passport")

    def verify(self) -> dict:
        return verify_chain(self.path) if self.path.exists() else dict(ok=True, entries=0, first_bad_line=None)


class DashboardService:
    def __init__(self, settings: Settings, db: AppDb, engine: EngineService, passports: PassportService, trust):
        self.s, self.db, self.engine, self.passports, self.trust = settings, db, engine, passports, trust

    def _library(self) -> dict:
        with evidence_db(self.s.engine.db_path) as c:
            docs = c.execute("SELECT COUNT(*) FROM documents WHERE near_dup_of IS NULL").fetchone()[0]
            by_type = {r[0]: r[1] for r in c.execute("SELECT doc_type, COUNT(*) FROM documents WHERE near_dup_of IS NULL GROUP BY doc_type")}
            rules = c.execute("SELECT COUNT(*) FROM rules").fetchone()[0]
            review = c.execute("SELECT COUNT(*) FROM review_queue").fetchone()[0]
        reviewed = self.db.one("SELECT COUNT(*) AS n FROM review_actions")["n"]
        return dict(documents=docs, by_type=by_type, rules=rules, review_open=max(review - reviewed, 0))

    async def _register_counts(self) -> dict:
        rows = await self.engine.call(self.engine.register)
        counts = Counter(r["status"] for r in rows)
        return dict(by_status={s: counts.get(s, 0) for s in STATUSES}, rules=len(rows), with_conflict=sum(1 for r in rows if r["n_values"] > 1))

    async def for_user(self, user) -> dict:
        if user.role == "end_user":
            mine = self.db.all("SELECT status, COUNT(*) AS n FROM questions WHERE user_id=? GROUP BY status", (user.id,))
            recent = self.db.all("SELECT id, text, status, final_value, created_at FROM questions WHERE user_id=? ORDER BY created_at DESC, rowid DESC LIMIT 5", (user.id,))
            esc = self.db.all("SELECT e.id, e.state, e.question_id, q.text FROM escalations e JOIN questions q ON q.id=e.question_id "
                              "WHERE q.user_id=? AND e.state IN ('open','in_review') ORDER BY e.created_at DESC LIMIT 5", (user.id,))
            return dict(role=user.role, questions=sum(r["n"] for r in mine), by_status={r["status"]: r["n"] for r in mine}, recent=recent, open_escalations=esc)
        reg = await self._register_counts()
        if user.role == "admin":
            esc = {r["state"]: r["n"] for r in self.db.all("SELECT state, COUNT(*) AS n FROM escalations GROUP BY state")}
            return dict(role=user.role, library=self._library(), register=reg, escalations=esc,
                        open_escalations=self.db.all(
                            "SELECT e.id, e.state, e.reason, e.created_at, q.text FROM escalations e JOIN questions q ON q.id=e.question_id "
                            "WHERE e.state IN ('open','in_review') ORDER BY e.created_at DESC LIMIT 5"),
                        jobs=self.db.all("SELECT id, filename, state, created_at FROM upload_jobs ORDER BY created_at DESC, rowid DESC LIMIT 5"),
                        trust=dict(version=self.trust.get()["version"], policy=self.trust.get()["config"]["policy"]))
        chain = self.passports.verify()                       # auditor
        recent = self.passports.list(None, "", 6, 0)
        return dict(role=user.role, register=reg, chain=chain, passports=recent["total"], recent=recent["items"],
                    trust_changes=len(self.trust.history()), library=self._library())
