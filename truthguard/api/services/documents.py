"""Document library: browse, upload (ingest in the background), review queue."""
from __future__ import annotations

import hashlib
import json
import re
import shutil
import uuid
from pathlib import Path
from typing import Optional

from fastapi import UploadFile

from ..core.database import AppDb, evidence_db, now
from ..core.errors import ApiError, bad_request, not_found
from ..core.security import User
from ..core.settings import Settings
from .engine import EngineService

ALLOWED = {".pdf": b"%PDF-", ".docx": b"PK\x03\x04", ".txt": None}
SAFE_NAME = re.compile(r"[^A-Za-z0-9._-]+")


def safe_filename(name: str) -> str:
    base = Path(name.replace("\\", "/")).name                  # drop any directory part
    base = SAFE_NAME.sub("_", base).strip("._") or "upload"
    stem, dot, ext = base.rpartition(".")
    return (stem[:80] + "." + ext) if dot else base[:80]


class DocumentService:
    def __init__(self, settings: Settings, db: AppDb, engine: EngineService):
        self.s, self.db, self.engine = settings, db, engine

    # ---- browse
    def list(self, q: str, doc_type: str, status: str, limit: int, offset: int) -> dict:
        where, args = ["near_dup_of IS NULL"], []
        if doc_type:
            where.append("doc_type=?"); args.append(doc_type)
        if status:
            where.append("status=?"); args.append(status)
        if q:
            like = "%" + q.replace("%", r"\%").replace("_", r"\_") + "%"
            where.append("(title LIKE ? ESCAPE '\\' OR doc_id LIKE ? ESCAPE '\\')"); args += [like, like]
        w = " WHERE " + " AND ".join(where)
        with evidence_db(self.s.engine.db_path) as c:
            total = c.execute(f"SELECT COUNT(*) FROM documents{w}", args).fetchone()[0]
            rows = [dict(r) for r in c.execute(
                f"SELECT doc_uid, doc_id, title, doc_type, authority, status, version, effective_date, expiry_date, fmt, parse_method, n_pages, "
                f"injection_flag, ingested_at FROM documents{w} ORDER BY effective_date DESC, doc_id LIMIT ? OFFSET ?", args + [limit, offset])]
            types = {r[0]: r[1] for r in c.execute("SELECT doc_type, COUNT(*) FROM documents WHERE near_dup_of IS NULL GROUP BY doc_type")}
            statuses = {r[0]: r[1] for r in c.execute("SELECT status, COUNT(*) FROM documents WHERE near_dup_of IS NULL GROUP BY status")}
        return dict(total=total, items=rows, facets=dict(doc_type=types, status=statuses))

    def detail(self, uid: str) -> dict:
        with evidence_db(self.s.engine.db_path) as c:
            d = c.execute("SELECT doc_uid, doc_id, title, doc_type, authority, status, version, issue_date, effective_date, expiry_date, filename, fmt, "
                          "parse_method, parse_conf, n_pages, near_dup_of, injection_flag, ingested_at FROM documents WHERE doc_uid=?", (uid,)).fetchone()
            if not d:
                raise not_found("Document")
            clauses = [dict(r) for r in c.execute(
                "SELECT chunk_id, clause_no, section, page, text, rule_key, topic, subject, region, value_text, unit, exception "
                "FROM chunks WHERE doc_uid=? AND kind='clause' ORDER BY ord", (uid,))]
            out_links = [dict(r) for r in c.execute(
                "SELECT l.type, l.explicit, l.confidence, l.clauses, l.to_uid AS uid, t.doc_id, t.title, t.doc_type FROM links l "
                "JOIN documents t ON t.doc_uid=l.to_uid WHERE l.from_uid=? AND l.resolved=1", (uid,))]
            in_links = [dict(r) for r in c.execute(
                "SELECT l.type, l.explicit, l.confidence, l.clauses, l.from_uid AS uid, t.doc_id, t.title, t.doc_type FROM links l "
                "JOIN documents t ON t.doc_uid=l.from_uid WHERE l.to_uid=? AND l.resolved=1", (uid,))]
            review = [dict(r) for r in c.execute("SELECT id, page, reason, detail FROM review_queue WHERE doc_uid=?", (uid,))]
        return dict(dict(d), clauses=clauses, links_out=out_links, links_in=in_links, review=review)

    # ---- upload
    async def upload(self, user: User, file: UploadFile) -> dict:
        name = safe_filename(file.filename or "upload")
        ext = Path(name).suffix.lower()
        if ext not in ALLOWED:
            raise bad_request("Only PDF, DOCX and TXT files can be uploaded.", "unsupported_type")
        limit = self.s.max_upload_mb * 1024 * 1024
        h, size, head, chunks = hashlib.sha256(), 0, b"", []
        while True:
            part = await file.read(1 << 20)
            if not part:
                break
            size += len(part)
            if size > limit:
                raise ApiError(413, "too_large", f"The file is larger than {self.s.max_upload_mb} MB.")
            if not head:
                head = part[:8]
            h.update(part)
            chunks.append(part)
        if size == 0:
            raise bad_request("The file is empty.", "empty_file")
        magic = ALLOWED[ext]
        if magic and not head.startswith(magic):
            raise bad_request("The file content does not match its extension.", "type_mismatch")
        if ext == ".txt" and (b"\x00" in b"".join(chunks)[:4096]):
            raise bad_request("The file does not look like text.", "type_mismatch")
        sha = h.hexdigest()
        folder = self.s.uploads_dir / sha[:24]
        folder.mkdir(parents=True, exist_ok=True)
        (folder / name).write_bytes(b"".join(chunks))
        jid = "J-" + uuid.uuid4().hex[:8].upper()
        self.db.run("INSERT INTO upload_jobs(id,filename,sha256,size,state,created_by,created_at) VALUES (?,?,?,?,?,?,?)",
                    (jid, name, sha, size, "queued", user.id, now()))
        self.engine.submit(self._run_job, jid, folder, name, sha)
        return self.job(jid)

    def _run_job(self, jid: str, folder: Path, name: str, sha: str) -> None:       # engine thread
        self.db.run("UPDATE upload_jobs SET state='running' WHERE id=?", (jid,))
        try:
            summary = self.engine.ingest(folder, jid, f"Ingest {name}", sha)
            self.db.run("UPDATE upload_jobs SET state='done', result_json=?, finished_at=? WHERE id=?", (json.dumps(summary, default=str), now(), jid))
        except Exception as e:
            self.db.run("UPDATE upload_jobs SET state='failed', error=?, finished_at=? WHERE id=?",
                        (f"Ingestion failed ({type(e).__name__}). The file was kept for another attempt.", now(), jid))

    def job(self, jid: str) -> dict:
        row = self.db.one("SELECT * FROM upload_jobs WHERE id=?", (jid,))
        if not row:
            raise not_found("Upload job")
        row["result"] = json.loads(row.pop("result_json")) if row.get("result_json") else None
        row.pop("result_json", None)
        return row

    def jobs(self, limit: int = 20) -> list:
        return [self.job(r["id"]) for r in self.db.all("SELECT id FROM upload_jobs ORDER BY created_at DESC, rowid DESC LIMIT ?", (limit,))]

    # ---- delete
    async def delete(self, user: User, uid: str) -> dict:
        """Remove a document and everything made from it, in one step. The answers already given keep their signed audit record."""
        removed = await self.engine.call(self.engine.delete_document, uid)
        if removed is None:
            raise not_found("Document")
        for rid in removed.pop("review_ids"):
            self.db.run("DELETE FROM review_actions WHERE review_id=?", (rid,))
        for sha in removed["sha256"]:
            self.db.run("DELETE FROM upload_jobs WHERE sha256=?", (sha,))
            shutil.rmtree(self.s.uploads_dir / sha[:24], ignore_errors=True)         # the copy kept for a retry
        self.db.run("INSERT INTO document_deletions(doc_uid,doc_id,title,deleted_by,deleted_at,removed_json) VALUES (?,?,?,?,?,?)",
                    (uid, removed["doc_id"], removed["title"], user.name, now(), json.dumps(removed, default=str)))
        return removed

    # ---- delete
    async def delete(self, user: User, uid: str) -> dict:
        """Remove a document and everything made from it, in one step. The answers already given keep their signed audit record."""
        removed = await self.engine.call(self.engine.delete_document, uid)
        if removed is None:
            raise not_found("Document")
        for rid in removed.pop("review_ids"):
            self.db.run("DELETE FROM review_actions WHERE review_id=?", (rid,))
        for sha in removed["sha256"]:
            self.db.run("DELETE FROM upload_jobs WHERE sha256=?", (sha,))
            shutil.rmtree(self.s.uploads_dir / sha[:24], ignore_errors=True)
        self.db.run("INSERT INTO document_deletions(doc_uid,doc_id,title,deleted_by,deleted_at,removed_json) VALUES (?,?,?,?,?,?)",
                    (uid, removed["doc_id"], removed["title"], user.name, now(), json.dumps(removed, default=str)))
        return removed

    # ---- review queue
    def review_queue(self, state: Optional[str]) -> list:
        with evidence_db(self.s.engine.db_path) as c:
            rows = [dict(r) for r in c.execute(
                "SELECT r.id, r.doc_uid, r.page, r.reason, r.detail, r.ts, d.doc_id, d.title FROM review_queue r "
                "LEFT JOIN documents d ON d.doc_uid=r.doc_uid ORDER BY r.id DESC")]
        actions = {a["review_id"]: a for a in self.db.all("SELECT * FROM review_actions")}
        for r in rows:
            a = actions.get(r["id"])
            r["state"] = a["state"] if a else "open"
            r["note"], r["acted_by"], r["acted_at"] = (a["note"], a["acted_by"], a["acted_at"]) if a else (None, None, None)
        return [r for r in rows if not state or r["state"] == state]

    def mark_reviewed(self, user: User, review_id: int, note: Optional[str]) -> dict:
        if not any(r["id"] == review_id for r in self.review_queue(None)):
            raise not_found("Review item")
        self.db.run("INSERT OR REPLACE INTO review_actions(review_id,state,note,acted_by,acted_at) VALUES (?,?,?,?,?)",
                    (review_id, "reviewed", note, user.name, now()))
        return next(r for r in self.review_queue(None) if r["id"] == review_id)
