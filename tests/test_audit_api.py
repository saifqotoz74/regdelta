import pytest
from fastapi.testclient import TestClient

from regdelta import pipeline, policy
from regdelta.api import app
from regdelta.audit import record, verify
from regdelta.db import connect, init
from regdelta.sources import federal_register

client = TestClient(app)


@pytest.fixture(scope="module", autouse=True)
def data():
    conn = connect()
    init(conn)
    if conn.execute("SELECT COUNT(*) c FROM documents").fetchone()["c"] == 0:
        policy.load_seed(conn)
        pipeline.run(conn, federal_register.load_fixture(), federal_register.fetch_text, actor="test")
    yield


def test_overview_endpoint():
    res = client.get("/api/overview")
    assert res.status_code == 200
    body = res.json()
    assert "counts" in body and "audit" in body
    assert body["audit"]["ok"] is True


def test_documents_and_detail():
    docs = client.get("/api/documents").json()["documents"]
    assert docs
    detail = client.get(f"/api/documents/{docs[0]['id']}").json()
    assert detail["doc_number"] == docs[0]["doc_number"]
    assert "obligations" in detail


def test_evidence_pack_renders():
    doc_id = client.get("/api/documents").json()["documents"][0]["id"]
    res = client.get(f"/api/documents/{doc_id}/evidence")
    assert res.status_code == 200
    assert "Evidence pack" in res.text


def test_audit_chain_detects_tampering():
    conn = connect()
    init(conn)
    record(conn, "test", "unit", "unit:1", {"a": 1})
    assert verify(conn)["ok"] is True
    conn.execute("UPDATE audit_log SET detail = '{\"a\": 2}' WHERE id = (SELECT MAX(id) FROM audit_log)")
    conn.commit()
    assert verify(conn)["ok"] is False


def test_decision_rejects_unknown_proposal():
    res = client.post("/api/proposals/999999/decision", json={"decision": "accept"})
    assert res.status_code == 404
