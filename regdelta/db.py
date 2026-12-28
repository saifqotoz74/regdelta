"""SQLite storage. One file, no server, so the whole product runs anywhere."""
from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

from .config import DB_PATH

SCHEMA = """
CREATE TABLE IF NOT EXISTS documents (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    doc_number TEXT UNIQUE NOT NULL,
    source TEXT NOT NULL DEFAULT 'federal_register',
    doc_type TEXT,
    title TEXT,
    agency TEXT,
    abstract TEXT,
    published_at TEXT,
    effective_on TEXT,
    html_url TEXT,
    citation TEXT,
    significant INTEGER DEFAULT 0,
    action TEXT,
    severity TEXT DEFAULT 'low',
    areas TEXT DEFAULT '[]',
    text TEXT,
    fetched_at TEXT
);
CREATE TABLE IF NOT EXISTS obligations (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    document_id INTEGER NOT NULL REFERENCES documents(id) ON DELETE CASCADE,
    idx INTEGER,
    text TEXT,
    kind TEXT,
    citation TEXT,
    in_regulatory_text INTEGER DEFAULT 0,
    areas TEXT DEFAULT '[]',
    days INTEGER,
    amounts TEXT DEFAULT '[]'
);
CREATE TABLE IF NOT EXISTS amendments (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    document_id INTEGER NOT NULL REFERENCES documents(id) ON DELETE CASCADE,
    part TEXT,
    section TEXT,
    action TEXT,
    instruction TEXT,
    new_text TEXT,
    amounts TEXT DEFAULT '[]'
);
CREATE TABLE IF NOT EXISTS thresholds (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    document_id INTEGER NOT NULL REFERENCES documents(id) ON DELETE CASCADE,
    from_amount REAL,
    to_amount REAL,
    from_label TEXT,
    to_label TEXT,
    text TEXT
);
CREATE TABLE IF NOT EXISTS policies (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    key TEXT UNIQUE NOT NULL,
    title TEXT,
    owner TEXT,
    area TEXT,
    version INTEGER DEFAULT 1,
    updated_at TEXT
);
CREATE TABLE IF NOT EXISTS sections (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    policy_id INTEGER NOT NULL REFERENCES policies(id) ON DELETE CASCADE,
    number TEXT,
    heading TEXT,
    body TEXT,
    tags TEXT DEFAULT '[]',
    order_idx INTEGER DEFAULT 0
);
CREATE TABLE IF NOT EXISTS impacts (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    document_id INTEGER NOT NULL REFERENCES documents(id) ON DELETE CASCADE,
    section_id INTEGER NOT NULL REFERENCES sections(id) ON DELETE CASCADE,
    score REAL,
    signals TEXT DEFAULT '[]',
    rationale TEXT,
    confidence TEXT DEFAULT 'medium',
    status TEXT DEFAULT 'open',
    created_at TEXT,
    UNIQUE(document_id, section_id)
);
CREATE TABLE IF NOT EXISTS proposals (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    impact_id INTEGER REFERENCES impacts(id) ON DELETE CASCADE,
    document_id INTEGER REFERENCES documents(id) ON DELETE CASCADE,
    section_id INTEGER REFERENCES sections(id) ON DELETE SET NULL,
    kind TEXT DEFAULT 'clause',
    title TEXT,
    before_text TEXT,
    after_text TEXT,
    diff TEXT,
    rationale TEXT,
    citations TEXT DEFAULT '[]',
    confidence TEXT DEFAULT 'medium',
    status TEXT DEFAULT 'pending',
    reviewer TEXT,
    comment TEXT,
    decided_at TEXT,
    applied_version INTEGER
);
CREATE TABLE IF NOT EXISTS policy_versions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    policy_id INTEGER NOT NULL REFERENCES policies(id) ON DELETE CASCADE,
    version INTEGER,
    note TEXT,
    snapshot TEXT,
    created_at TEXT
);
CREATE TABLE IF NOT EXISTS audit_log (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts TEXT,
    actor TEXT,
    action TEXT,
    entity TEXT,
    detail TEXT,
    prev_hash TEXT,
    hash TEXT
);
CREATE INDEX IF NOT EXISTS idx_obligations_doc ON obligations(document_id);
CREATE INDEX IF NOT EXISTS idx_impacts_doc ON impacts(document_id);
CREATE INDEX IF NOT EXISTS idx_impacts_section ON impacts(section_id);
"""


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def connect(path: Path | str | None = None) -> sqlite3.Connection:
    p = Path(path or DB_PATH)
    p.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(p)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def init(conn: sqlite3.Connection) -> None:
    conn.executescript(SCHEMA)
    conn.commit()


def j(value) -> str:
    return json.dumps(value, ensure_ascii=False)


def uj(value, default=None):
    if value in (None, ""):
        return default
    try:
        return json.loads(value)
    except (TypeError, ValueError):
        return default
