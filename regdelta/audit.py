"""Append-only audit log with a hash chain.

Each entry hashes the previous hash, so deleting or editing history breaks the
chain and can be detected with `regdelta verify-audit`.
"""
from __future__ import annotations

import hashlib
import json
import sqlite3

from .db import now


def _hash(prev: str, payload: dict) -> str:
    body = json.dumps(payload, sort_keys=True, ensure_ascii=False)
    return hashlib.sha256((prev + body).encode("utf-8")).hexdigest()


def record(conn: sqlite3.Connection, actor: str, action: str, entity: str, detail: dict) -> str:
    row = conn.execute("SELECT hash FROM audit_log ORDER BY id DESC LIMIT 1").fetchone()
    prev = row["hash"] if row else "genesis"
    payload = {"ts": now(), "actor": actor, "action": action, "entity": entity, "detail": detail}
    h = _hash(prev, payload)
    conn.execute(
        "INSERT INTO audit_log (ts, actor, action, entity, detail, prev_hash, hash) VALUES (?,?,?,?,?,?,?)",
        (payload["ts"], actor, action, entity, json.dumps(detail, ensure_ascii=False), prev, h),
    )
    conn.commit()
    return h


def verify(conn: sqlite3.Connection) -> dict:
    rows = conn.execute("SELECT * FROM audit_log ORDER BY id").fetchall()
    prev = "genesis"
    for r in rows:
        payload = {
            "ts": r["ts"],
            "actor": r["actor"],
            "action": r["action"],
            "entity": r["entity"],
            "detail": json.loads(r["detail"] or "{}"),
        }
        if r["prev_hash"] != prev or _hash(prev, payload) != r["hash"]:
            return {"ok": False, "broken_at": r["id"], "entries": len(rows)}
        prev = r["hash"]
    return {"ok": True, "entries": len(rows), "head": prev}
