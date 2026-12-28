import pytest

from regdelta import pipeline, policy
from regdelta.db import connect, init
from regdelta.match import find_amount_match
from regdelta.sources import federal_register


@pytest.fixture(scope="module")
def seeded():
    conn = connect()
    init(conn)
    policy.load_seed(conn)
    docs = federal_register.load_fixture()
    pipeline.run(conn, docs, federal_register.fetch_text, actor="test")
    yield conn
    conn.close()


def test_amount_match_finds_policy_language():
    assert find_amount_match("the threshold at $59 million", 59_000_000) == "$59 million"
    assert find_amount_match("threshold of $59,000,000", 59_000_000) == "$59,000,000"
    assert find_amount_match("no numbers here", 59_000_000) is None


def test_pipeline_produces_impacts_and_proposals(seeded):
    impacts = seeded.execute("SELECT COUNT(*) c FROM impacts").fetchone()["c"]
    proposals = seeded.execute("SELECT COUNT(*) c FROM proposals").fetchone()["c"]
    assert impacts > 0
    assert proposals > 0


def test_threshold_proposal_changes_the_number(seeded):
    row = seeded.execute("SELECT * FROM proposals WHERE kind='threshold'").fetchone()
    assert row, "expected a threshold draft from the HMDA rule"
    assert "$59 million" in row["before_text"]
    assert "$61 million" in row["after_text"]
    assert "-" in row["diff"] and "+" in row["diff"]


def test_accepting_a_proposal_applies_text_and_versions_policy():
    from regdelta.api import decide, get_proposal
    from regdelta.db import connect, init

    conn = connect()
    init(conn)
    pending = conn.execute("SELECT * FROM proposals WHERE status='pending' AND section_id IS NOT NULL LIMIT 1").fetchone()
    assert pending, "expected a pending proposal"
    before = conn.execute("SELECT body FROM sections WHERE id=?", (pending["section_id"],)).fetchone()["body"]
    result = decide(pending["id"], {"decision": "accept", "reviewer": "test.analyst", "comment": "ok"})
    assert result["status"] == "accepted"
    after = conn.execute("SELECT body FROM sections WHERE id=?", (pending["section_id"],)).fetchone()["body"]
    assert after != before
    assert result["applied_version"] and result["applied_version"] > 1


def test_rejecting_keeps_policy_untouched(seeded):
    from regdelta.api import decide
    row = seeded.execute("SELECT * FROM proposals WHERE status='pending' AND section_id IS NOT NULL LIMIT 1").fetchone()
    if not row:
        pytest.skip("no pending proposal left")
    before = seeded.execute("SELECT body FROM sections WHERE id=?", (row["section_id"],)).fetchone()["body"]
    decide(row["id"], {"decision": "reject", "reviewer": "test.analyst", "comment": "not applicable"})
    after = seeded.execute("SELECT body FROM sections WHERE id=?", (row["section_id"],)).fetchone()["body"]
    assert before == after
