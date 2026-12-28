"""The pipeline: ingest -> extract -> match -> draft."""
from __future__ import annotations

import sqlite3

from . import extract, match, policy
from .audit import record
from .config import AREAS
from .db import j, now, uj
from .extract import ACTOR as ACTOR_OBLIGATION
from .draft import draft_clause_amendment, draft_gap, draft_threshold_amendment, unified

IMPACT_FLOOR = 0.32
MAX_IMPACTS_PER_DOC = 4


def ingest(conn: sqlite3.Connection, docs: list[dict], text_fn, actor: str = "system") -> dict:
    added, updated = 0, 0
    for doc in docs:
        number = doc["document_number"]
        text = text_fn(doc) or doc.get("abstract") or ""
        row = conn.execute("SELECT id FROM documents WHERE doc_number = ?", (number,)).fetchone()
        values = (
            doc.get("type"),
            doc.get("title"),
            doc.get("agency"),
            doc.get("abstract"),
            doc.get("publication_date"),
            doc.get("effective_on"),
            doc.get("html_url"),
            doc.get("citation"),
            1 if doc.get("significant") else 0,
            doc.get("action"),
            text,
            now(),
        )
        if row:
            conn.execute(
                """UPDATE documents SET doc_type=?, title=?, agency=?, abstract=?, published_at=?,
                   effective_on=?, html_url=?, citation=?, significant=?, action=?, text=?, fetched_at=?
                   WHERE doc_number=?""",
                values + (number,),
            )
            updated += 1
        else:
            conn.execute(
                """INSERT INTO documents (doc_number, doc_type, title, agency, abstract, published_at,
                   effective_on, html_url, citation, significant, action, text, fetched_at)
                   VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                (number,) + values,
            )
            added += 1
    conn.commit()
    record(conn, actor, "documents.ingest", f"{len(docs)} documents", {"added": added, "updated": updated})
    return {"added": added, "updated": updated}


def analyse_documents(conn: sqlite3.Connection, actor: str = "system") -> dict:
    rows = conn.execute("SELECT * FROM documents").fetchall()
    processed = 0
    for row in rows:
        doc = dict(row)
        result = extract.analyse(doc.get("text") or "", doc)
        conn.execute(
            "UPDATE documents SET severity=?, areas=? WHERE id=?",
            (result["severity"], j(result["areas"]), doc["id"]),
        )
        conn.execute("DELETE FROM obligations WHERE document_id=?", (doc["id"],))
        conn.execute("DELETE FROM amendments WHERE document_id=?", (doc["id"],))
        conn.execute("DELETE FROM thresholds WHERE document_id=?", (doc["id"],))
        for ob in result["obligations"]:
            conn.execute(
                """INSERT INTO obligations (document_id, idx, text, kind, citation, in_regulatory_text, areas, days, amounts)
                   VALUES (?,?,?,?,?,?,?,?,?)""",
                (
                    doc["id"], ob["idx"], ob["text"], ob["kind"], ob["citation"],
                    1 if ob["in_regulatory_text"] else 0, j(ob["areas"]), ob["days"], j(ob["amounts"]),
                ),
            )
        for am in result["amendments"]:
            conn.execute(
                """INSERT INTO amendments (document_id, part, section, action, instruction, new_text, amounts)
                   VALUES (?,?,?,?,?,?,?)""",
                (doc["id"], am["part"], am["section"], am["action"], am["instruction"], am["new_text"], j(am["amounts"])),
            )
        for th in result["thresholds"]:
            conn.execute(
                """INSERT INTO thresholds (document_id, from_amount, to_amount, from_label, to_label, text)
                   VALUES (?,?,?,?,?,?)""",
                (doc["id"], th["from_amount"], th["to_amount"], th["from_label"], th["to_label"], th["text"]),
            )
        processed += 1
    conn.commit()
    record(conn, actor, "documents.analyse", f"{processed} documents", {})
    return {"processed": processed}


def _doc_obligations(conn, doc_id: int) -> list[dict]:
    rows = conn.execute("SELECT * FROM obligations WHERE document_id=? ORDER BY idx", (doc_id,)).fetchall()
    out = []
    for r in rows:
        d = dict(r)
        d["areas"] = uj(r["areas"], []) or []
        d["amounts"] = uj(r["amounts"], []) or []
        out.append(d)
    return out


def match_impacts(conn: sqlite3.Connection, actor: str = "system") -> dict:
    sections = conn.execute("SELECT * FROM sections").fetchall()
    docs = conn.execute("SELECT * FROM documents").fetchall()
    created = 0
    for doc in docs:
        obligations = _doc_obligations(conn, doc["id"])
        amendments = [dict(a) for a in conn.execute("SELECT * FROM amendments WHERE document_id=?", (doc["id"],))]
        thresholds = [dict(t) for t in conn.execute("SELECT * FROM thresholds WHERE document_id=?", (doc["id"],))]
        ctx = match.build_doc_context(doc, obligations, amendments, thresholds)
        if not ctx["areas"] and not ctx["thresholds"]:
            continue
        scored = []
        for section in sections:
            result = match.score_section(section, ctx)
            if result["score"] >= IMPACT_FLOOR:
                scored.append((result, section))
        scored.sort(key=lambda pair: pair[0]["score"], reverse=True)
        for result, section in scored[:MAX_IMPACTS_PER_DOC]:
            conn.execute(
                """INSERT INTO impacts (document_id, section_id, score, signals, rationale, confidence, status, created_at)
                   VALUES (?,?,?,?,?,?, 'open', ?)
                   ON CONFLICT(document_id, section_id) DO UPDATE SET
                     score=excluded.score, signals=excluded.signals, rationale=excluded.rationale,
                     confidence=excluded.confidence""",
                (
                    doc["id"], section["id"], result["score"], j(result["signals"]),
                    match.rationale_text(result["signals"], dict(doc)), result["confidence"], now(),
                ),
            )
            created += 1
    conn.commit()
    record(conn, actor, "impacts.match", f"{created} impacts", {})
    return {"impacts": created}


def draft_proposals(conn: sqlite3.Connection, actor: str = "system") -> dict:
    rows = conn.execute(
        """SELECT i.*, d.doc_number, d.title AS doc_title, d.html_url, d.effective_on, d.severity,
                  s.number, s.heading, s.body, s.tags, s.order_idx, s.id AS sid, s.policy_id
           FROM impacts i
           JOIN documents d ON d.id = i.document_id
           JOIN sections s ON s.id = i.section_id
           WHERE i.status = 'open'
           ORDER BY i.document_id, i.score DESC"""
    ).fetchall()
    drafted = 0
    seen_clause_keys: set[tuple[str, str]] = set()
    clause_per_doc: dict[int, int] = {}
    for row in rows:
        existing = conn.execute("SELECT id FROM proposals WHERE impact_id=?", (row["id"],)).fetchone()
        if existing:
            continue
        doc = dict(row)
        doc["doc_number"] = row["doc_number"]
        obligations = _doc_obligations(conn, row["document_id"])
        signals = uj(row["signals"], []) or []
        threshold_signal = next((s for s in signals if s["type"] == "threshold"), None)
        section = dict(row)
        section["id"] = row["sid"]
        doc_thresholds = conn.execute("SELECT COUNT(*) c FROM thresholds WHERE document_id=?", (row["document_id"],)).fetchone()["c"]
        if threshold_signal:
            draft = draft_threshold_amendment(section, threshold_signal, doc)
        elif doc_thresholds:
            # A threshold-adjustment rule changes numbers, not obligations.
            continue
        else:
            # Only operative text (the amendatory half) may become policy
            # language. Preamble discussion stays as evidence, not as a clause.
            area_tags = set(uj(row["tags"], []) or [])
            relevant = [o for o in obligations if o["in_regulatory_text"] or ACTOR_OBLIGATION.search(o["text"] or "")]
            if area_tags:
                relevant = [o for o in relevant if set(o["areas"]) & area_tags] or relevant
            if clause_per_doc.get(row["document_id"], 0) >= 2:
                continue
            draft = draft_clause_amendment(section, relevant, doc, row["effective_on"])
            if draft:
                key = (row["doc_number"], (draft["after_text"] or "")[-400:])
                if key in seen_clause_keys:
                    continue
                seen_clause_keys.add(key)
                clause_per_doc[row["document_id"]] = clause_per_doc.get(row["document_id"], 0) + 1
        if not draft:
            continue
        policy_row = conn.execute("SELECT key FROM policies WHERE id=?", (row["policy_id"],)).fetchone()
        path = f"policies/{policy_row['key']}.md"
        citations = [
            {
                "document": row["doc_number"],
                "title": row["doc_title"],
                "url": row["html_url"],
                "section": threshold_signal.get("to_label") if threshold_signal else (obligations[0]["citation"] if obligations else None),
            }
        ]
        conn.execute(
            """INSERT INTO proposals (impact_id, document_id, section_id, kind, title, before_text, after_text,
               diff, rationale, citations, confidence, status)
               VALUES (?,?,?,?,?,?,?,?,?,?,?,'pending')""",
            (
                row["id"], row["document_id"], row["section_id"], draft["kind"], draft["title"],
                draft["before_text"], draft["after_text"], unified(draft["before_text"], draft["after_text"], path),
                draft["rationale"], j(citations), draft["confidence"],
            ),
        )
        drafted += 1

    # Gap proposals: areas a rule covers that no policy section owns.
    covered = set()
    for section in conn.execute("SELECT tags FROM sections").fetchall():
        covered.update(uj(section["tags"], []) or [])
    for doc in conn.execute("SELECT * FROM documents WHERE severity IN ('high','critical')").fetchall():
        obligations = _doc_obligations(conn, doc["id"])
        if not obligations:
            continue
        if doc["severity"] != "critical":
            continue
        areas = list(uj(doc["areas"], []) or [])[:2]
        for ob in obligations:
            for a in ob["areas"]:
                if a not in areas and len(areas) < 2:
                    areas.append(a)
        for area in sorted(set(areas) - covered):
            ob_area = [o for o in obligations if area in o["areas"] and o["in_regulatory_text"]]
            if len(ob_area) < 3:
                continue
            key = f"gap:{doc['doc_number']}:{area}"
            existing = conn.execute("SELECT id FROM proposals WHERE impact_id IS NULL AND title LIKE ?", (f"%{key}%",)).fetchone()
            if existing:
                continue
            draft = draft_gap(dict(doc), area, ob_area, doc["effective_on"])
            if not draft:
                continue
            draft["title"] = f"{draft['title']} [{key}]"
            conn.execute(
                """INSERT INTO proposals (impact_id, document_id, section_id, kind, title, before_text, after_text,
                   diff, rationale, citations, confidence, status)
                   VALUES (NULL,?,NULL,?,?,?,?,?,?,?,?,'pending')""",
                (
                    doc["id"], draft["kind"], draft["title"], draft["before_text"], draft["after_text"],
                    unified(draft["before_text"], draft["after_text"], f"policies/new-{area}.md"),
                    draft["rationale"],
                    j([{"document": doc["doc_number"], "title": doc["title"], "url": doc["html_url"]}]),
                    draft["confidence"],
                ),
            )
            drafted += 1
    conn.commit()
    record(conn, actor, "proposals.draft", f"{drafted} proposals", {})
    return {"proposals": drafted}


def run(conn: sqlite3.Connection, docs: list[dict], text_fn, actor: str = "system") -> dict:
    if conn.execute("SELECT COUNT(*) c FROM policies").fetchone()["c"] == 0:
        policy.load_seed(conn, actor)
    stats = {"ingest": ingest(conn, docs, text_fn, actor)}
    stats["analyse"] = analyse_documents(conn, actor)
    stats["match"] = match_impacts(conn, actor)
    stats["draft"] = draft_proposals(conn, actor)
    return stats
