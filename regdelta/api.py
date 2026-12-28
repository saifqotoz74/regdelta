"""HTTP API and the single-page UI."""
from __future__ import annotations

import sqlite3
from pathlib import Path

from fastapi import Body, FastAPI, HTTPException, Query
from fastapi.responses import FileResponse, PlainTextResponse
from fastapi.staticfiles import StaticFiles

from . import pipeline, policy
from .audit import record, verify
from .config import WEB_DIR
from .db import connect, init, j, now, uj
from .sources import federal_register

app = FastAPI(title="Regdelta", version="0.1.0", docs_url="/api/docs", redoc_url=None)


def db() -> sqlite3.Connection:
    conn = connect()
    init(conn)
    return conn


@app.get("/api/overview")
def overview():
    conn = db()
    counts = {
        "documents": conn.execute("SELECT COUNT(*) c FROM documents").fetchone()["c"],
        "rules": conn.execute("SELECT COUNT(*) c FROM documents WHERE doc_type='Rule'").fetchone()["c"],
        "proposed_rules": conn.execute("SELECT COUNT(*) c FROM documents WHERE doc_type='Proposed Rule'").fetchone()["c"],
        "obligations": conn.execute("SELECT COUNT(*) c FROM obligations").fetchone()["c"],
        "impacts": conn.execute("SELECT COUNT(*) c FROM impacts").fetchone()["c"],
        "pending": conn.execute("SELECT COUNT(*) c FROM proposals WHERE status='pending'").fetchone()["c"],
        "accepted": conn.execute("SELECT COUNT(*) c FROM proposals WHERE status='accepted'").fetchone()["c"],
        "policies": conn.execute("SELECT COUNT(*) c FROM policies").fetchone()["c"],
    }
    severity = {r["severity"]: r["c"] for r in conn.execute(
        "SELECT severity, COUNT(*) c FROM documents GROUP BY severity")}
    recent = [dict(r) for r in conn.execute(
        """SELECT id, doc_number, title, agency, doc_type, published_at, effective_on, severity,
                  (SELECT COUNT(*) FROM impacts i WHERE i.document_id = documents.id) AS impact_count,
                  (SELECT COUNT(*) FROM proposals p WHERE p.document_id = documents.id AND p.status='pending') AS pending_count
           FROM documents ORDER BY published_at DESC LIMIT 8""")]
    by_area = [dict(r) for r in conn.execute(
        """SELECT area, COUNT(*) c FROM (
             SELECT json_each.value AS area FROM documents, json_each(documents.areas)
           ) GROUP BY area ORDER BY c DESC LIMIT 8""")]
    return {"counts": counts, "severity": severity, "recent": recent, "areas": by_area,
            "audit": verify(conn)}


@app.get("/api/documents")
def list_documents(q: str | None = None, agency: str | None = None, severity: str | None = None, limit: int = 100):
    conn = db()
    sql = """SELECT d.id, d.doc_number, d.title, d.agency, d.doc_type, d.published_at, d.effective_on,
                    d.severity, d.areas, d.abstract,
                    (SELECT COUNT(*) FROM impacts i WHERE i.document_id = d.id) AS impact_count,
                    (SELECT COUNT(*) FROM proposals p WHERE p.document_id = d.id AND p.status='pending') AS pending_count
             FROM documents d WHERE 1=1"""
    params: list = []
    if q:
        sql += " AND (d.title LIKE ? OR d.abstract LIKE ? OR d.doc_number LIKE ?)"
        params += [f"%{q}%"] * 3
    if agency:
        sql += " AND d.agency = ?"
        params.append(agency)
    if severity:
        sql += " AND d.severity = ?"
        params.append(severity)
    sql += " ORDER BY d.published_at DESC LIMIT ?"
    params.append(limit)
    rows = [dict(r) for r in conn.execute(sql, params)]
    for r in rows:
        r["areas"] = uj(r["areas"], [])
    return {"documents": rows, "count": len(rows)}


@app.get("/api/documents/{doc_id}")
def get_document(doc_id: int):
    conn = db()
    row = conn.execute("SELECT * FROM documents WHERE id=?", (doc_id,)).fetchone()
    if not row:
        raise HTTPException(404, "document not found")
    doc = dict(row)
    doc["areas"] = uj(doc["areas"], [])
    doc.pop("text", None)
    doc["obligations"] = []
    for o in conn.execute("SELECT * FROM obligations WHERE document_id=? ORDER BY in_regulatory_text DESC, idx", (doc_id,)):
        d = dict(o)
        d["areas"] = uj(d["areas"], [])
        doc["obligations"].append(d)
    doc["amendments"] = [dict(a) for a in conn.execute("SELECT * FROM amendments WHERE document_id=?", (doc_id,))]
    doc["thresholds"] = [dict(t) for t in conn.execute("SELECT * FROM thresholds WHERE document_id=?", (doc_id,))]
    doc["impacts"] = []
    for i in conn.execute(
        """SELECT i.*, s.number, s.heading, p.key AS policy_key, p.title AS policy_title
           FROM impacts i JOIN sections s ON s.id=i.section_id JOIN policies p ON p.id=s.policy_id
           WHERE i.document_id=? ORDER BY i.score DESC""", (doc_id,)):
        d = dict(i)
        d["signals"] = uj(d["signals"], [])
        doc["impacts"].append(d)
    doc["proposals"] = [dict(p) for p in conn.execute(
        """SELECT id, kind, title, status, confidence FROM proposals WHERE document_id=? ORDER BY id""", (doc_id,))]
    return doc


@app.get("/api/policies")
def list_policies():
    conn = db()
    out = []
    for p in conn.execute("SELECT * FROM policies ORDER BY title"):
        d = dict(p)
        d["sections"] = conn.execute("SELECT COUNT(*) c FROM sections WHERE policy_id=?", (p["id"],)).fetchone()["c"]
        d["impacts"] = conn.execute(
            "SELECT COUNT(*) c FROM impacts i JOIN sections s ON s.id=i.section_id WHERE s.policy_id=?", (p["id"],)
        ).fetchone()["c"]
        d["pending"] = conn.execute(
            """SELECT COUNT(*) c FROM proposals pr JOIN sections s ON s.id=pr.section_id
               WHERE s.policy_id=? AND pr.status='pending'""", (p["id"],)).fetchone()["c"]
        out.append(d)
    return {"policies": out}


@app.get("/api/policies/{policy_id}")
def get_policy(policy_id: int):
    conn = db()
    p = conn.execute("SELECT * FROM policies WHERE id=?", (policy_id,)).fetchone()
    if not p:
        raise HTTPException(404, "policy not found")
    sections = []
    for s in conn.execute("SELECT * FROM sections WHERE policy_id=? ORDER BY order_idx", (policy_id,)):
        d = dict(s)
        d["tags"] = uj(d["tags"], [])
        d["proposals"] = [dict(x) for x in conn.execute(
            "SELECT id, title, kind, status FROM proposals WHERE section_id=? ORDER BY id DESC", (s["id"],))]
        sections.append(d)
    versions = [dict(v) for v in conn.execute(
        "SELECT id, version, note, created_at FROM policy_versions WHERE policy_id=? ORDER BY version DESC", (policy_id,))]
    out = dict(p)
    out["sections"] = sections
    out["versions"] = versions
    return out


def _relevant_obligations(conn, doc_id: int, after_text: str) -> list[dict]:
    """Obligations quoted by this draft first, then the rest of the operative text."""
    rows = [dict(o) for o in conn.execute(
        "SELECT text, kind, citation FROM obligations WHERE document_id=? AND in_regulatory_text=1 ORDER BY idx LIMIT 40",
        (doc_id,))]
    quoted = [r for r in rows if r["text"][:60] in after_text]
    rest = [r for r in rows if r not in quoted]
    return (quoted + rest)[:3]


@app.get("/api/proposals")
def list_proposals(status: str | None = "pending"):
    conn = db()
    sql = """SELECT pr.id, pr.kind, pr.title, pr.status, pr.confidence, pr.section_id,
                    s.number AS section_number, s.heading AS section_heading,
                    p.key AS policy_key, p.title AS policy_title,
                    d.doc_number, d.title AS doc_title, d.agency, d.published_at, d.severity
             FROM proposals pr
             LEFT JOIN sections s ON s.id = pr.section_id
             LEFT JOIN policies p ON p.id = s.policy_id
             LEFT JOIN documents d ON d.id = pr.document_id"""
    params: list = []
    if status and status != "all":
        sql += " WHERE pr.status = ?"
        params.append(status)
    sql += " ORDER BY CASE d.severity WHEN 'critical' THEN 0 WHEN 'high' THEN 1 WHEN 'medium' THEN 2 ELSE 3 END, d.published_at DESC, pr.id"
    return {"proposals": [dict(r) for r in conn.execute(sql, params)]}


@app.get("/api/proposals/{proposal_id}")
def get_proposal(proposal_id: int):
    conn = db()
    row = conn.execute("SELECT * FROM proposals WHERE id=?", (proposal_id,)).fetchone()
    if not row:
        raise HTTPException(404, "proposal not found")
    out = dict(row)
    out["citations"] = uj(out["citations"], [])
    if out["section_id"]:
        sec = conn.execute(
            """SELECT s.*, p.key AS policy_key, p.title AS policy_title, p.version
               FROM sections s JOIN policies p ON p.id=s.policy_id WHERE s.id=?""", (out["section_id"],)).fetchone()
        out["section"] = dict(sec) if sec else None
        if out["section"]:
            out["section"]["tags"] = uj(out["section"]["tags"], [])
    if out["impact_id"]:
        imp = conn.execute("SELECT * FROM impacts WHERE id=?", (out["impact_id"],)).fetchone()
        out["impact"] = dict(imp) if imp else None
        if out["impact"]:
            out["impact"]["signals"] = uj(out["impact"]["signals"], [])
    doc = conn.execute("SELECT * FROM documents WHERE id=?", (out["document_id"],)).fetchone()
    if doc:
        out["document"] = {
            "doc_number": doc["doc_number"], "title": doc["title"], "agency": doc["agency"],
            "html_url": doc["html_url"], "published_at": doc["published_at"],
            "effective_on": doc["effective_on"], "severity": doc["severity"],
            "obligations": _relevant_obligations(conn, doc["id"], out.get("after_text") or ""),
        }
    return out


@app.post("/api/proposals/{proposal_id}/decision")
def decide(proposal_id: int, payload: dict = Body(...)):
    conn = db()
    row = conn.execute("SELECT * FROM proposals WHERE id=?", (proposal_id,)).fetchone()
    if not row:
        raise HTTPException(404, "proposal not found")
    decision = (payload.get("decision") or "").lower()
    if decision not in {"accept", "reject"}:
        raise HTTPException(400, "decision must be accept or reject")
    reviewer = payload.get("reviewer") or "compliance.analyst"
    comment = payload.get("comment") or ""
    if row["status"] != "pending":
        raise HTTPException(409, f"proposal already {row['status']}")

    applied_version = None
    if decision == "accept":
        final_text = (payload.get("edited_text") or row["after_text"] or "").strip()
        if row["section_id"]:
            policy.apply_edit(conn, row["section_id"], final_text)
            sec = conn.execute("SELECT policy_id, number FROM sections WHERE id=?", (row["section_id"],)).fetchone()
            applied_version = policy.commit_version(
                conn, sec["policy_id"], f"Applied proposal #{proposal_id}: {row['title']}", reviewer
            )
        conn.execute(
            "UPDATE proposals SET status='accepted', reviewer=?, comment=?, decided_at=?, applied_version=?, after_text=? WHERE id=?",
            (reviewer, comment, now(), applied_version, final_text, proposal_id),
        )
        if row["impact_id"]:
            conn.execute("UPDATE impacts SET status='addressed' WHERE id=?", (row["impact_id"],))
    else:
        conn.execute(
            "UPDATE proposals SET status='rejected', reviewer=?, comment=?, decided_at=? WHERE id=?",
            (reviewer, comment, now(), proposal_id),
        )
        if row["impact_id"]:
            conn.execute("UPDATE impacts SET status='dismissed' WHERE id=?", (row["impact_id"],))
    conn.commit()
    record(conn, reviewer, f"proposal.{decision}", f"proposal:{proposal_id}",
           {"title": row["title"], "comment": comment, "version": applied_version})
    return {"id": proposal_id, "status": decision + "ed", "applied_version": applied_version}


@app.get("/api/audit")
def audit_log(limit: int = 200):
    conn = db()
    rows = [dict(r) for r in conn.execute("SELECT * FROM audit_log ORDER BY id DESC LIMIT ?", (limit,))]
    return {"entries": rows, "chain": verify(conn)}


@app.get("/api/documents/{doc_id}/evidence", response_class=PlainTextResponse)
def evidence(doc_id: int):
    conn = db()
    doc = conn.execute("SELECT * FROM documents WHERE id=?", (doc_id,)).fetchone()
    if not doc:
        raise HTTPException(404, "document not found")
    lines = [f"# Evidence pack — {doc['doc_number']}", "", f"**{doc['title']}**", ""]
    lines += [
        f"- Agency: {doc['agency']}",
        f"- Type: {doc['doc_type']}",
        f"- Published: {doc['published_at']}",
        f"- Effective: {doc['effective_on'] or 'not stated'}",
        f"- Source: {doc['html_url']}",
        "",
        "## Extracted obligations",
    ]
    for o in conn.execute("SELECT * FROM obligations WHERE document_id=? ORDER BY in_regulatory_text DESC, idx LIMIT 20", (doc_id,)):
        lines.append(f"- ({o['kind']}) {o['text']} — *{o['citation']}*")
    lines += ["", "## CFR amendments"]
    for a in conn.execute("SELECT * FROM amendments WHERE document_id=?", (doc_id,)):
        lines.append(f"- {a['action']} §{a['section']}: {a['instruction'][:300]}")
    lines += ["", "## Policy impact and proposals"]
    for p in conn.execute(
        """SELECT pr.*, s.number, s.heading, pol.title AS policy_title FROM proposals pr
           LEFT JOIN sections s ON s.id=pr.section_id LEFT JOIN policies pol ON pol.id=s.policy_id
           WHERE pr.document_id=? ORDER BY pr.id""", (doc_id,)):
        lines.append(f"### {p['policy_title'] or 'New policy'} §{p['number'] or '-'} — {p['status']}")
        lines.append(p["rationale"] or "")
        lines.append("```diff")
        lines.append(p["diff"] or "")
        lines.append("```")
    lines += ["", "## Audit chain", "```"]
    for e in conn.execute("SELECT * FROM audit_log ORDER BY id DESC LIMIT 20"):
        lines.append(f"{e['ts']} {e['actor']} {e['action']} {e['entity']} {e['hash'][:12]}")
    lines.append("```")
    return "\n".join(lines)


@app.post("/api/refresh")
def refresh(days: int = Query(90), limit: int = Query(20)):
    conn = db()
    docs = federal_register.fetch_documents(days=days, per_agency=limit)
    if not docs:
        raise HTTPException(502, "no documents returned by the Federal Register API")
    stats = pipeline.run(conn, docs, federal_register.fetch_text, actor="scheduler")
    return {"fetched": len(docs), **stats}


@app.get("/")
def index():
    return FileResponse(Path(WEB_DIR) / "index.html")


app.mount("/static", StaticFiles(directory=str(WEB_DIR)), name="static")
