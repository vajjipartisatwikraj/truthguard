"""Upload -> background ingestion -> engine reload. Works on a copy of the data folder so the corpus stays untouched."""
from __future__ import annotations

import shutil
import time

import pytest
from fastapi.testclient import TestClient

from truthguard.api.core.settings import Settings
from truthguard.api.main import create_app
from truthguard.config import ROOT, Config

CSRF = {"X-TruthGuard-CSRF": "1"}
DOC = """Circular: Test Rule - operational update
Management of Acme Industrial Group issues this circular regarding Test Rule.
Document ID: AC-CIR-9999
Type: Circular
Version: 1.0
Authority: Management circular
Status: APPROVED
Issue date: 2025-06-01
Effective date: 2025-06-10
Expiry date: none
Issued by: Test Author
Document control
This circular takes effect on 2025-06-10.
Provisions
2.1 The widget inspection interval for Facilities staff at regional offices is 45 calendar days.
Contact
For questions contact the policy owner.
"""


@pytest.fixture(scope="module")
def client(tmp_path_factory):
    src = ROOT / "data"
    if not (src / "truthguard.db").exists():
        pytest.skip("evidence store not built")
    work = tmp_path_factory.mktemp("work")
    shutil.copytree(src, work / "data", ignore=shutil.ignore_patterns("audit", "reports", "uploads", "app.db", "dev_traces.db"))
    shutil.copytree(src / "reports", work / "data" / "reports")
    s = Settings(engine=Config(data_dir=work / "data"), state_dir=work / "state", dev_mode=True, jwt_secret="t" * 40, eager_engine=False)
    with TestClient(create_app(s)) as c:
        c.post("/api/auth/demo-login", json={"role": "admin"}, headers=CSRF)
        yield c


def test_upload_is_ingested_in_the_background(client):
    before = client.get("/api/documents", params={"limit": 1}).json()["total"]
    r = client.post("/api/documents/upload", files={"file": ("Test circular.txt", DOC.encode(), "text/plain")}, headers=CSRF)
    assert r.status_code == 202, r.text
    jid = r.json()["id"]
    job = r.json()
    for _ in range(120):
        job = client.get(f"/api/documents/jobs/{jid}").json()
        if job["state"] in ("done", "failed"):
            break
        time.sleep(1)
    assert job["state"] == "done", job
    assert job["result"]["ingested"] == 1 and job["result"]["doc_uid"]
    assert client.get("/api/documents", params={"limit": 1}).json()["total"] == before + 1
    detail = client.get(f"/api/documents/{job['result']['doc_uid']}").json()
    assert detail["doc_id"] == "AC-CIR-9999" and detail["clauses"]

    # the engine was reloaded on the new data and still answers
    client.post("/api/auth/demo-login", json={"role": "end_user"}, headers=CSRF)
    q = client.post("/api/questions", json={"question": "What is the widget inspection interval for Facilities staff at regional offices?"}, headers=CSRF)
    assert q.status_code == 200 and q.json()["sources"]

    # uploading the same file again is recognised as a duplicate
    client.post("/api/auth/demo-login", json={"role": "admin"}, headers=CSRF)
    r2 = client.post("/api/documents/upload", files={"file": ("again.txt", DOC.encode(), "text/plain")}, headers=CSRF)
    jid2 = r2.json()["id"]
    for _ in range(120):
        job2 = client.get(f"/api/documents/jobs/{jid2}").json()
        if job2["state"] in ("done", "failed"):
            break
        time.sleep(1)
    assert job2["state"] == "done" and job2["result"]["ingested"] == 0 and job2["result"]["duplicate"] >= 1

    runs = client.get("/api/dev/workflows", params={"kind": "ingest"}).json()["items"]
    steps = [s["key"] for s in client.get(f"/api/dev/workflows/{runs[-1]['id']}").json()["steps"]]
    assert "parse" in steps or "intake" in steps
