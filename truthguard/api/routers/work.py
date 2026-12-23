"""Routes for asking, escalations, documents, trust rules, and the read-only registers."""
from __future__ import annotations

from typing import Optional

from fastapi import APIRouter, Depends, File, Path, Query, Request, UploadFile

from ..core.errors import not_found
from ..core.security import User, current_user, require_roles
from ..middleware.http import rate_limited
from ..schemas.models import AskRequest, EscalateRequest, EscalationUpdate, ReviewAction, TrustConfigUpdate

router = APIRouter(prefix="/api")

END_USER, ADMIN, AUDITOR = "end_user", "admin", "auditor"
Q_ID = Path(pattern=r"^Q-[0-9A-F]{8}$")
E_ID = Path(pattern=r"^E-[0-9A-F]{8}$")
J_ID = Path(pattern=r"^J-[0-9A-F]{8}$")
DOC_UID = Path(pattern=r"^D-[0-9a-f]{12}$")
HASH = Path(pattern=r"^[0-9a-f]{64}$")
STATUS = r"^(CONSISTENT|CONFLICT_RESOLVED|UNRESOLVED|NOT_COVERED|NEEDS_CLARIFICATION)$"


def svc(request: Request):
    return request.app.state.svc


# ---------------------------------------------------------------- questions
@router.post("/questions", tags=["questions"], dependencies=[Depends(rate_limited("ask", 30))])
async def ask(body: AskRequest, request: Request, user: User = Depends(require_roles(END_USER, ADMIN))):
    return await svc(request).questions.ask(user, body.question, body.region, body.subject, body.facts)


@router.get("/questions", tags=["questions"])
def list_questions(request: Request, status: Optional[str] = Query(None, pattern=STATUS), limit: int = Query(30, ge=1, le=100),
                   offset: int = Query(0, ge=0), user: User = Depends(require_roles(END_USER, ADMIN))):
    return svc(request).questions.list(user, status, limit, offset)


@router.get("/questions/{qid}", tags=["questions"])
def get_question(request: Request, qid: str = Q_ID, user: User = Depends(require_roles(END_USER, ADMIN))):
    return svc(request).questions.get(user, qid)


@router.post("/questions/{qid}/escalate", tags=["questions"])
def escalate(body: EscalateRequest, request: Request, qid: str = Q_ID, user: User = Depends(require_roles(END_USER))):
    svc(request).questions.get(user, qid)                          # also checks ownership
    return svc(request).escalations.create(qid, "user", body.reason, user.name)


# ---------------------------------------------------------------- escalations
@router.get("/escalations", tags=["escalations"])
def list_escalations(request: Request, state: Optional[str] = Query(None, pattern=r"^(open|in_review|resolved|dismissed)$"),
                     user: User = Depends(require_roles(ADMIN))):
    return dict(items=svc(request).escalations.list(state))


@router.get("/escalations/{eid}", tags=["escalations"])
def get_escalation(request: Request, eid: str = E_ID, user: User = Depends(require_roles(ADMIN))):
    s = svc(request)
    e = s.escalations.get(eid)
    return dict(e, question=s.questions.get(user, e["question_id"]))


@router.patch("/escalations/{eid}", tags=["escalations"])
def update_escalation(body: EscalationUpdate, request: Request, eid: str = E_ID, user: User = Depends(require_roles(ADMIN))):
    return svc(request).escalations.update(eid, user, body.action, body.resolution_value, body.note)


# ---------------------------------------------------------------- documents
@router.get("/documents", tags=["documents"])
def list_documents(request: Request, q: str = Query("", max_length=100), doc_type: str = Query("", pattern=r"^(|DIRECTIVE|POLICY|AMENDMENT|CIRCULAR|NOTICE|FAQ)$"),
                   status: str = Query("", pattern=r"^(|APPROVED|DRAFT)$"), limit: int = Query(25, ge=1, le=100), offset: int = Query(0, ge=0),
                   user: User = Depends(require_roles(ADMIN, AUDITOR))):
    return svc(request).documents.list(q.strip(), doc_type, status, limit, offset)


@router.post("/documents/upload", tags=["documents"], status_code=202, dependencies=[Depends(rate_limited("upload", 10))])
async def upload_document(request: Request, file: UploadFile = File(...), user: User = Depends(require_roles(ADMIN))):
    return await svc(request).documents.upload(user, file)


@router.get("/documents/jobs", tags=["documents"])
def list_jobs(request: Request, user: User = Depends(require_roles(ADMIN))):
    return dict(items=svc(request).documents.jobs())


@router.get("/documents/jobs/{jid}", tags=["documents"])
def get_job(request: Request, jid: str = J_ID, user: User = Depends(require_roles(ADMIN))):
    return svc(request).documents.job(jid)


@router.get("/documents/{uid}", tags=["documents"])
def get_document(request: Request, uid: str = DOC_UID, user: User = Depends(require_roles(ADMIN, AUDITOR))):
    return svc(request).documents.detail(uid)


@router.delete("/documents/{uid}", tags=["documents"], dependencies=[Depends(rate_limited("delete", 20))])
async def delete_document(request: Request, uid: str = DOC_UID, user: User = Depends(require_roles(ADMIN))):
    return await svc(request).documents.delete(user, uid)
@router.get("/review-queue", tags=["documents"])
def review_queue(request: Request, state: Optional[str] = Query(None, pattern=r"^(open|reviewed)$"), user: User = Depends(require_roles(ADMIN))):
    return dict(items=svc(request).documents.review_queue(state))


@router.post("/review-queue/{rid}/reviewed", tags=["documents"])
def mark_reviewed(body: ReviewAction, request: Request, rid: int = Path(ge=1), user: User = Depends(require_roles(ADMIN))):
    return svc(request).documents.mark_reviewed(user, rid, body.note)


# ---------------------------------------------------------------- trust rules
@router.get("/trust-config", tags=["trust"])
def get_trust(request: Request, user: User = Depends(require_roles(ADMIN, AUDITOR))):
    return svc(request).trust.get()


@router.get("/trust-config/history", tags=["trust"])
def trust_history(request: Request, user: User = Depends(require_roles(ADMIN, AUDITOR))):
    return dict(items=svc(request).trust.history())


@router.put("/trust-config", tags=["trust"])
async def update_trust(body: TrustConfigUpdate, request: Request, user: User = Depends(require_roles(ADMIN))):
    s = svc(request)
    out = s.trust.update(body.config, body.note, user.name)
    if not out["unchanged"]:
        await s.engine.call(s.engine.apply_trust)
    return out


# ---------------------------------------------------------------- registers (read-only)
@router.get("/register", tags=["register"])
async def conflict_register(request: Request, status: Optional[str] = Query(None, pattern=STATUS), conflicts_only: bool = True,
                            q: str = Query("", max_length=100), limit: int = Query(50, ge=1, le=200), offset: int = Query(0, ge=0),
                            user: User = Depends(require_roles(ADMIN, AUDITOR))):
    s = svc(request)
    rows = await s.engine.call(s.engine.register)
    counts: dict = {}
    for r in rows:
        counts[r["status"]] = counts.get(r["status"], 0) + 1
    sel = [r for r in rows if (not conflicts_only or r["n_values"] > 1) and (not status or r["status"] == status)
           and (not q or q.lower() in f"{r['topic']} {r['subject']} {r['region'] or ''}".lower())]
    return dict(total=len(sel), items=sel[offset:offset + limit], by_status=counts)


@router.get("/register/rule", tags=["register"])
async def rule_detail(request: Request, key: str = Query(min_length=3, max_length=300), user: User = Depends(require_roles(ADMIN, AUDITOR))):
    s = svc(request)
    out = await s.engine.call(s.engine.rule_detail, key)
    if out is None:
        raise not_found("Rule")
    return out


@router.get("/passports", tags=["passports"])
def list_passports(request: Request, status: Optional[str] = Query(None, pattern=STATUS), q: str = Query("", max_length=100),
                   limit: int = Query(30, ge=1, le=100), offset: int = Query(0, ge=0), user: User = Depends(require_roles(ADMIN, AUDITOR))):
    return svc(request).passports.list(status, q, limit, offset)


@router.get("/passports/verify", tags=["passports"])
def verify_passports(request: Request, user: User = Depends(require_roles(ADMIN, AUDITOR))):
    return svc(request).passports.verify()


@router.get("/passports/{h}", tags=["passports"])
def get_passport(request: Request, h: str = HASH, user: User = Depends(require_roles(ADMIN, AUDITOR))):
    return svc(request).passports.get(h)


@router.get("/dashboard", tags=["dashboard"])
async def dashboard(request: Request, user: User = Depends(current_user)):
    return await svc(request).dashboard.for_user(user)
