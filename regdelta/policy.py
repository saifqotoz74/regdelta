"""Internal policy library: parse, store and version policy sections."""
from __future__ import annotations

import json
import re
import sqlite3
from pathlib import Path

from .audit import record
from .config import POLICY_SEED
from .db import j, now


def parse_policy_file(path: Path) -> dict:
    text = path.read_text(encoding="utf-8")
    meta: dict = {}
    body = text
    if text.startswith("---"):
        _, fm, body = text.split("---", 2)
        for line in fm.strip().splitlines():
            if ":" not in line:
                continue
            key, value = line.split(":", 1)
            value = value.strip()
            if value.startswith("[") and value.endswith("]"):
                meta[key.strip()] = [v.strip().strip("'\"") for v in value[1:-1].split(",") if v.strip()]
            else:
                meta[key.strip()] = value.strip("'\"")
    sections = []
    current = None
    for line in body.splitlines():
        m = re.match(r"^##\s+(?:§\s*)?([\w\.\-]+)\s*(.*)$", line)
        if m:
            if current:
                sections.append(current)
            current = {"number": m.group(1), "heading": m.group(2).strip(), "lines": []}
        elif current is not None:
            current["lines"].append(line)
    if current:
        sections.append(current)
    out = []
    for s in sections:
        text_body = "\n".join(s["lines"]).strip()
        out.append(
            {
                "number": s["number"],
                "heading": s["heading"],
                "body": text_body,
            }
        )
    meta["sections"] = out
    return meta


def load_seed(conn: sqlite3.Connection, actor: str = "seed") -> int:
    count = 0
    for path in sorted(POLICY_SEED.glob("*.md")):
        meta = parse_policy_file(path)
        key = meta.get("key") or path.stem
        existing = conn.execute("SELECT id FROM policies WHERE key = ?", (key,)).fetchone()
        if existing:
            policy_id = existing["id"]
            conn.execute(
                "UPDATE policies SET title=?, owner=?, area=?, updated_at=? WHERE id=?",
                (meta.get("title"), meta.get("owner"), meta.get("area"), now(), policy_id),
            )
            conn.execute("DELETE FROM sections WHERE policy_id = ?", (policy_id,))
        else:
            cur = conn.execute(
                "INSERT INTO policies (key, title, owner, area, version, updated_at) VALUES (?,?,?,?,1,?)",
                (key, meta.get("title"), meta.get("owner"), meta.get("area"), now()),
            )
            policy_id = cur.lastrowid
        tags = meta.get("tags") or []
        for i, s in enumerate(meta["sections"]):
            conn.execute(
                "INSERT INTO sections (policy_id, number, heading, body, tags, order_idx) VALUES (?,?,?,?,?,?)",
                (policy_id, s["number"], s["heading"], s["body"], j(tags), i),
            )
        count += 1
    conn.commit()
    if count:
        record(conn, actor, "policy.seed", f"{count} policies", {"source": str(POLICY_SEED)})
    return count


def snapshot(conn: sqlite3.Connection, policy_id: int) -> dict:
    policy = conn.execute("SELECT * FROM policies WHERE id = ?", (policy_id,)).fetchone()
    sections = conn.execute(
        "SELECT number, heading, body FROM sections WHERE policy_id = ? ORDER BY order_idx", (policy_id,)
    ).fetchall()
    return {
        "key": policy["key"],
        "title": policy["title"],
        "version": policy["version"],
        "sections": [dict(s) for s in sections],
    }


def commit_version(conn: sqlite3.Connection, policy_id: int, note: str, actor: str) -> int:
    policy = conn.execute("SELECT version FROM policies WHERE id = ?", (policy_id,)).fetchone()
    version = (policy["version"] or 1) + 1
    snap = snapshot(conn, policy_id)
    snap["version"] = version
    conn.execute("UPDATE policies SET version = ?, updated_at = ? WHERE id = ?", (version, now(), policy_id))
    conn.execute(
        "INSERT INTO policy_versions (policy_id, version, note, snapshot, created_at) VALUES (?,?,?,?,?)",
        (policy_id, version, note, json.dumps(snap, ensure_ascii=False), now()),
    )
    conn.commit()
    record(conn, actor, "policy.version", f"policy:{policy_id}", {"version": version, "note": note})
    return version


def apply_edit(conn: sqlite3.Connection, section_id: int, new_body: str) -> None:
    conn.execute("UPDATE sections SET body = ? WHERE id = ?", (new_body, section_id))
    conn.commit()
