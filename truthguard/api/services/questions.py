"""Questions and escalations."""
from __future__ import annotations

import json
import uuid
from typing import Optional

from fastapi.encoders import jsonable_encoder

from ..core.database import AppDb, now
from ..core.errors import ApiError, conflict, not_found
from ..core.security import User
from .engine import EngineService
from .tracing import NullTracer, step

STATES = ("open", "in_review", "resolved", "dismissed")


def _new_id(prefix: str) -> str:
    return f"{prefix}-{uuid.uuid4().hex[:8].upper()}"


class EscalationService:
    def __init__(self, db: AppDb, tracer=None):
        self.db, self.tracer = db, tracer or NullTracer()

    def create(self, question_id: str, source: str, reason: str, by: str) -> dict:
        existing = self.db.one("SELECT id FROM escalations WHERE question_id=? AND state IN ('open','in_review')", (question_id,))
        if existing:
            raise conflict("This question is already escalated.")
        eid, ts = _new_id("E"), now()
        self.db.run("INSERT INTO escalations(id,question_id,source,reason,state,created_by,created_at,updated_at) VALUES (?,?,?,?,?,?,?,?)",
                    (eid, question_id, source, reason, "open", by, ts, ts))
        q = self.db.one("SELECT text, status FROM questions WHERE id=?", (question_id,)) or {}
        self.tracer.record("escalation", eid, f"Escalation {eid}", [
            step("created", "Escalation raised", dict(source=source, reason=reason, raised_by=by, question=q.get("text"), answer_status=q.get("status"))),
            step("queued", "Waiting for a knowledge admin", dict(state="open"))], status="warn")
        return self.get(eid)

    def get(self, eid: str) -> dict:
        row = self.db.one("SELECT e.*, q.text AS question_text, q.status AS answer_status, q.final_value AS answer_value "
                          "FROM escalations e JOIN questions q ON q.id=e.question_id WHERE e.id=?", (eid,))
        if not row:
            raise not_found("Escalation")
        return row

    def for_question(self, question_id: str) -> Optional[dict]:
        row = self.db.one("SELECT id FROM escalations WHERE question_id=? ORDER BY created_at DESC LIMIT 1", (question_id,))
        return self.get(row["id"]) if row else None

    def list(self, state: Optional[str], limit: int = 100) -> list:
        sql = ("SELECT e.*, q.text AS question_text, q.status AS answer_status, q.final_value AS answer_value "
               "FROM escalations e JOIN questions q ON q.id=e.question_id")
        args: tuple = ()
        if state:
            sql += " WHERE e.state=?"
            args = (state,)
        return self.db.all(sql + " ORDER BY CASE e.state WHEN 'open' THEN 0 WHEN 'in_review' THEN 1 ELSE 2 END, e.created_at DESC LIMIT ?", args + (limit,))

    def update(self, eid: str, user: User, action: str, value: Optional[str], note: Optional[str]) -> dict:
        e = self.get(eid)
        s = e["state"]
        label = {"take": "Taken for review", "resolve": "Resolved", "dismiss": "Dismissed", "reopen": "Reopened"}[action]
        if action == "take" and s == "open":
            new = "in_review"
        elif action == "resolve" and s in ("open", "in_review"):
            if not (value or note):
                raise ApiError(422, "invalid_input", "Give the value that applies or a note explaining the decision.")
            new = "resolved"
        elif action == "dismiss" and s in ("open", "in_review"):
            if not note:
                raise ApiError(422, "invalid_input", "Say why the escalation is dismissed.")
            new = "dismissed"
        elif action == "reopen" and s in ("resolved", "dismissed"):
            new = "open"
        else:
            raise conflict(f"An escalation that is {s.replace('_', ' ')} cannot be changed this way.")
        self.db.run("UPDATE escalations SET state=?, assignee=?, resolution_value=?, resolution_note=?, updated_at=? WHERE id=?",
                    (new, user.name if new != "open" else None, value if new == "resolved" else None,
                     note if new in ("resolved", "dismissed") else None, now(), eid))
        self.tracer.record("escalation", eid, f"Escalation {eid}", [
            step(action, label, dict(by=user.name, state=new, resolution_value=value, note=note))],
            status="ok" if new in ("resolved", "dismissed") else "warn")
        return self.get(eid)


class QuestionService:
    def __init__(self, db: AppDb, engine: EngineService, escalations: EscalationService, tracer=None):
        self.db, self.engine, self.escalations, self.tracer = db, engine, escalations, tracer or NullTracer()

    async def ask(self, user: User, question: str, region: Optional[str], subject: Optional[str] = None, facts: Optional[str] = None) -> dict:
        result = await self.engine.call(self.engine.ask, question, region, subject, facts)
        trace = result.pop("_trace")
        qid = _new_id("Q")
        result = jsonable_encoder(result)
        self.db.run("INSERT INTO questions(id,user_id,text,region,status,final_value,result_json,passport_hash,trust_version,created_at) VALUES (?,?,?,?,?,?,?,?,?,?)",
                    (qid, user.id, question, result["region"], result["status"], result["final_value"], json.dumps(result),
                     result["passport_hash"], result["trust_version"], now()))
        self.tracer.record("ask", qid, question, trace, status="warn" if result["status"] in ("UNRESOLVED", "NEEDS_CLARIFICATION") else "ok",
                           summary=dict(status=result["status"], value=result["final_value"], asked_by=user.role))
        if result["status"] == "UNRESOLVED":
            self.escalations.create(qid, "auto", "The sources conflict and the rules cannot decide between them.", "system")
        return self.get(user, qid)

    def get(self, user: User, qid: str) -> dict:
        row = self.db.one("SELECT * FROM questions WHERE id=?", (qid,))
        if not row or (user.role == "end_user" and row["user_id"] != user.id):
            raise not_found("Question")
        out = json.loads(row["result_json"])
        return dict(out, id=row["id"], asked_at=row["created_at"], asked_by=row["user_id"], escalation=self.escalations.for_question(qid))

    def list(self, user: User, status: Optional[str], limit: int = 50, offset: int = 0) -> dict:
        where, args = [], []
        if user.role == "end_user":
            where.append("user_id=?")
            args.append(user.id)
        if status:
            where.append("status=?")
            args.append(status)
        w = (" WHERE " + " AND ".join(where)) if where else ""
        total = self.db.one(f"SELECT COUNT(*) AS n FROM questions{w}", tuple(args))["n"]
        rows = self.db.all(f"SELECT id, text, status, final_value, created_at, user_id, passport_hash FROM questions{w} "
                           "ORDER BY created_at DESC, rowid DESC LIMIT ? OFFSET ?", tuple(args) + (limit, offset))
        return dict(total=total, items=rows)
