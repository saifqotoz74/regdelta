"""Command line entry point: python -m regdelta <command>."""
from __future__ import annotations

import argparse
import json
import sys

from . import pipeline, policy
from .audit import verify
from .config import DB_PATH
from .db import connect, init
from .sources import federal_register


def _conn():
    conn = connect()
    init(conn)
    return conn


def cmd_seed(args):
    conn = _conn()
    n = policy.load_seed(conn)
    docs = federal_register.load_fixture()
    if not docs:
        print("no fixture documents found")
        return
    stats = pipeline.run(conn, docs, federal_register.fetch_text, actor="seed")
    print(json.dumps({"policies": n, **stats}, indent=2))


def cmd_ingest(args):
    conn = _conn()
    docs = federal_register.fetch_documents(days=args.days, per_agency=args.limit)
    print(f"fetched {len(docs)} documents")
    stats = pipeline.run(conn, docs, federal_register.fetch_text, actor="cli")
    print(json.dumps(stats, indent=2))


def cmd_analyse(args):
    conn = _conn()
    print(json.dumps({
        "analyse": pipeline.analyse_documents(conn),
        "match": pipeline.match_impacts(conn),
        "draft": pipeline.draft_proposals(conn),
    }, indent=2))


def cmd_serve(args):
    import uvicorn

    uvicorn.run("regdelta.api:app", host=args.host, port=args.port, reload=False)


def cmd_export(args):
    conn = _conn()
    row = conn.execute("SELECT id FROM documents WHERE doc_number=?", (args.document,)).fetchone()
    if not row:
        print("unknown document", file=sys.stderr)
        sys.exit(1)
    from .api import evidence

    print(evidence(row["id"]))


def cmd_verify(args):
    conn = _conn()
    print(json.dumps(verify(conn), indent=2))


def main(argv=None):
    parser = argparse.ArgumentParser(prog="regdelta", description="Regulatory change to policy diffs")
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("seed", help="load the demo policy library and cached rules")
    p.set_defaults(func=cmd_seed)

    p = sub.add_parser("ingest", help="fetch current rules from the Federal Register and run the pipeline")
    p.add_argument("--days", type=int, default=120)
    p.add_argument("--limit", type=int, default=20)
    p.set_defaults(func=cmd_ingest)

    p = sub.add_parser("analyse", help="re-run extraction, matching and drafting over stored documents")
    p.set_defaults(func=cmd_analyse)

    p = sub.add_parser("serve", help="start the web app")
    p.add_argument("--host", default="127.0.0.1")
    p.add_argument("--port", type=int, default=8000)
    p.set_defaults(func=cmd_serve)

    p = sub.add_parser("export", help="print the evidence pack for a document number")
    p.add_argument("document")
    p.set_defaults(func=cmd_export)

    p = sub.add_parser("verify-audit", help="check the audit hash chain")
    p.set_defaults(func=cmd_verify)

    args = parser.parse_args(argv)
    args.func(args)


if __name__ == "__main__":
    main()
