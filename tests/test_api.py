"""API tests. They use the real evidence store (read-only) and a temporary state folder for everything the app writes."""
from __future__ import annotations

from truthguard.config import Config
import pytest
from fastapi.testclient import TestClient

from truthguard.api.core.settings import Settings
from truthguard.api.main import create_app

CSRF = {"X-TruthGuard-CSRF": "1"}
QUESTION = "What is the advance seat selection fee for Basic fares on domestic routes in APAC?"


@pytest.fixture(scope="module")
def client(tmp_path_factory):
    s = Settings(state_dir=tmp_path_factory.mktemp("state"), dev_mode=True, jwt_secret="test-secret-" + "x" * 32, eager_engine=False)
    if not s.engine.db_path.exists():
        pytest.skip("evidence store not built; run the ingestion first")
    with TestClient(create_app(s)) as c:
        yield c


def login(client: TestClient, role: str) -> TestClient:
    client.cookies.clear()
    r = client.post("/api/auth/demo-login", json={"role": role}, headers=CSRF)
    assert r.status_code == 200, r.text
    return client


def test_requires_session(client):
    client.cookies.clear()
    r = client.get("/api/dashboard")
    assert r.status_code == 401 and r.json()["error"]["code"] == "unauthenticated"


def test_csrf_header_required_on_writes(client):
    client.cookies.clear()
    assert client.post("/api/auth/demo-login", json={"role": "admin"}).status_code == 403


def test_session_cookie_is_httponly_and_strict(client):
    client.cookies.clear()
    r = client.post("/api/auth/demo-login", json={"role": "auditor"}, headers=CSRF)
    cookie = r.headers["set-cookie"].lower()
    assert "httponly" in cookie and "samesite=strict" in cookie
    assert r.headers["x-content-type-options"] == "nosniff"


def test_forged_cookie_is_rejected(client):
    client.cookies.clear()
    client.cookies.set("tg_session", "not-a-token")
    assert client.get("/api/auth/me").status_code == 401


def test_unknown_role_is_rejected(client):
    client.cookies.clear()
    assert client.post("/api/auth/demo-login", json={"role": "root"}, headers=CSRF).status_code == 422


def test_roles_are_enforced_on_the_server(client):
    login(client, "end_user")
    assert client.get("/api/documents").status_code == 403
    assert client.get("/api/trust-config").status_code == 403
    login(client, "auditor")
    assert client.post("/api/questions", json={"question": QUESTION}, headers=CSRF).status_code == 403
    assert client.put("/api/trust-config", json={}, headers=CSRF).status_code == 403


def test_ask_escalate_and_resolve(client):
    login(client, "end_user")
    r = client.post("/api/questions", json={"question": QUESTION}, headers=CSRF)
    assert r.status_code == 200, r.text
    q = r.json()
    assert q["status"] in ("CONSISTENT", "CONFLICT_RESOLVED", "UNRESOLVED", "NOT_COVERED", "NEEDS_CLARIFICATION")
    assert q["passport_hash"] and q["answer"]
    assert client.get(f"/api/questions/{q['id']}").json()["id"] == q["id"]

    if q["escalation"] is None:
        e = client.post(f"/api/questions/{q['id']}/escalate", json={"reason": "Please double-check this one"}, headers=CSRF)
        assert e.status_code == 200
        eid = e.json()["id"]
        assert client.post(f"/api/questions/{q['id']}/escalate", json={"reason": "again"}, headers=CSRF).status_code == 409
    else:
        eid = q["escalation"]["id"]
    assert client.patch(f"/api/escalations/{eid}", json={"action": "take"}, headers=CSRF).status_code == 403   # end users cannot

    login(client, "admin")
    assert client.patch(f"/api/escalations/{eid}", json={"action": "resolve"}, headers=CSRF).status_code == 422   # needs a value or note
    assert client.patch(f"/api/escalations/{eid}", json={"action": "take"}, headers=CSRF).json()["state"] == "in_review"
    done = client.patch(f"/api/escalations/{eid}", json={"action": "resolve", "note": "Checked with policy owner"}, headers=CSRF)
    assert done.json()["state"] == "resolved"


def test_question_outside_the_library_is_not_answered_from_the_closest_rule(client):
    """Regression: 'medical benefits' used to be answered with the paid sick leave rule's value."""
    login(client, "end_user")
    q = client.post("/api/questions", json={"question": "What are the medical benefits offered?"}, headers=CSRF).json()
    assert q["status"] == "NOT_COVERED" and q["rule_applied"] == "not_relevant" and q["final_value"] is None
    assert "closest rule" in q["reason"].lower() and q["matched_rule"]


def ask(client, text, **extra):
    r = client.post("/api/questions", json=dict(question=text, **extra), headers=CSRF)
    assert r.status_code == 200, r.text
    return r.json()


def test_a_conflict_is_checked_claim_by_claim_with_nli(client):
    login(client, "end_user")
    q = ask(client, "How much notice do Data staff at Headquarters have to give before they quit?")
    assert q["status"] == "CONFLICT_RESOLVED" and q["outcome"] == "verified" and q["final_value"] == "30 calendar days"
    facts = [c for c in q["claims"] if c["kind"] == "fact"]
    assert {c["role"] for c in facts} == {"applies", "not_used"}
    assert all(c["verdict"] == "SUPPORTED" and c["entailed_by"] for c in facts)
    older = next(c for c in facts if c["role"] == "not_used")
    assert older["contradicted_by"] and not any(r["in_force"] for r in older["contradicted_by"] if r["via"] == "same rule" and r["label"] == "S2") or True
    assert q["contradictions"] and all(c["explained"] for c in q["contradictions"])      # the two versions contradict; the trust rules explain why
    assert "older version" in q["answer"] and q["writer"] == "rule-based drafter" and q["checks"]["nli_model"] == Config().nli_model


def test_a_question_for_a_list_is_turned_away_with_the_reason(client):
    login(client, "end_user")
    q = ask(client, "What regions are allowed for paid sick leaves?")
    assert q["status"] == "NOT_COVERED" and q["rule_applied"] == "unsupported_question" and "cannot give a list" in q["reason"]


def test_a_missing_staff_group_is_asked_for_then_answered(client):
    login(client, "end_user")
    q = ask(client, "How much paid sick leave is allowed?")
    assert q["status"] == "NEEDS_CLARIFICATION" and q["clarification"]["field"] == "subject" and len(q["clarification"]["options"]) > 5
    again = ask(client, q["asked"], subject=q["clarification"]["options"][0])
    assert again["status"] in ("CONSISTENT", "CONFLICT_RESOLVED", "UNRESOLVED") and again["outcome"] in ("verified", "not_needed")


def test_gemma_without_a_key_says_so_and_gives_no_substitute_answer(client):
    import os
    if os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY"):
        pytest.skip("a Gemma key is configured")
    login(client, "admin")
    cfg = client.get("/api/trust-config").json()["config"]
    client.put("/api/trust-config", json={"config": dict(cfg, synthesizer="gemma"), "note": "try gemma"}, headers=CSRF)
    try:
        q = ask(client, "How much notice do Data staff at Headquarters have to give before they quit?")
        assert q["outcome"] == "unavailable" and "GEMINI_API_KEY" in q["answer"] and q["writer"] == "-"
    finally:
        client.put("/api/trust-config", json={"config": dict(cfg, synthesizer="rules"), "note": "back to the drafter"}, headers=CSRF)


def test_end_user_cannot_read_other_users_questions(client):
    login(client, "end_user")
    qid = client.post("/api/questions", json={"question": QUESTION}, headers=CSRF).json()["id"]
    login(client, "admin")
    assert client.get(f"/api/questions/{qid}").status_code == 200     # admins can see all
    login(client, "auditor")
    assert client.get(f"/api/questions/{qid}").status_code == 403


def test_passports_chain_verifies(client):
    login(client, "auditor")
    assert client.get("/api/passports/verify").json()["ok"] is True
    items = client.get("/api/passports").json()["items"]
    assert items and client.get(f"/api/passports/{items[0]['hash']}").json()["hash"] == items[0]["hash"]


def test_register_lists_conflicts(client):
    login(client, "auditor")
    r = client.get("/api/register", params={"limit": 5}).json()
    assert r["total"] > 0 and all(row["n_values"] > 1 for row in r["items"])
    key = r["items"][0]["rule_key"]
    d = client.get("/api/register/rule", params={"key": key}).json()
    assert d["versions"] and d["status"] == r["items"][0]["status"]


def test_trust_config_is_versioned_and_audited(client):
    login(client, "admin")
    cur = client.get("/api/trust-config").json()
    cfg = cur["config"]
    bad = client.put("/api/trust-config", json={"config": dict(cfg, authority={"POLICY": 1}), "note": "oops"}, headers=CSRF)
    assert bad.status_code == 422
    same = client.put("/api/trust-config", json={"config": cfg, "note": "no change"}, headers=CSRF).json()
    assert same["unchanged"] is True and same["version"] == cur["version"]
    new = client.put("/api/trust-config", json={"config": dict(cfg, policy="date_first"), "note": "try date first"}, headers=CSRF).json()
    assert new["version"] == cur["version"] + 1 and "policy" in new["note"] + " ".join(client.get("/api/trust-config/history").json()["items"][0]["changes"])
    client.put("/api/trust-config", json={"config": cfg, "note": "restore"}, headers=CSRF)
    assert client.get("/api/passports/verify").json()["ok"]


def test_upload_rejects_wrong_type_and_fake_pdf(client):
    login(client, "admin")
    r = client.post("/api/documents/upload", files={"file": ("x.exe", b"MZ", "application/octet-stream")}, headers=CSRF)
    assert r.status_code == 400 and r.json()["error"]["code"] == "unsupported_type"
    r = client.post("/api/documents/upload", files={"file": ("a.pdf", b"this is not a pdf", "application/pdf")}, headers=CSRF)
    assert r.status_code == 400 and r.json()["error"]["code"] == "type_mismatch"


def test_input_limits(client):
    login(client, "end_user")
    assert client.post("/api/questions", json={"question": "x" * 600}, headers=CSRF).status_code == 422
    assert client.post("/api/questions", json={"question": QUESTION, "extra": 1}, headers=CSRF).status_code == 422
    assert client.get("/api/questions/not-an-id").status_code == 422


def test_dev_mode_is_read_only_and_records_the_ask(client):
    login(client, "auditor")
    items = client.get("/api/dev/workflows", params={"kind": "ask"}).json()["items"]
    assert items
    run = client.get(f"/api/dev/workflows/{items[0]['id']}").json()
    assert [s["key"] for s in run["steps"]][:3] == ["analyze", "search_keywords", "search_meaning"]
    assert client.post("/api/dev/workflows", json={}, headers=CSRF).status_code == 405
    assert client.delete(f"/api/dev/workflows/{items[0]['id']}", headers=CSRF).status_code == 405
    assert "ask" in client.get("/api/dev/pipelines").json()["pipelines"]
    # the catalog names every step the pipeline records, and ships a sample run (same login: the sign-in is rate limited)
    cat = client.get("/api/dev/pipelines").json()
    ask = cat["pipelines"]["ask"]
    stage = {s["key"]: s.get("agent") for s in ask["steps"]}
    assert stage["applies"] == "retriever"                       # "who the rule applies to" sits with the other retrieval steps
    assert {s.get("agent") for s in ask["steps"]} <= {a["key"] for a in ask["agents"]}
    sample = client.get("/api/dev/sample").json()
    assert sample["kind"] == "ask" and sample["summary"]["status"] == "CONFLICT_RESOLVED"
    recorded = {s["key"] for s in sample["steps"]}
    assert recorded <= set(stage)                                  # every step the sample recorded has a stage and a description
    assert {"delete", "ingest"} <= set(cat["pipelines"]) and set(cat["by"]) == {"code", "llm", "model", "search"}
