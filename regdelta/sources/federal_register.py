"""Federal Register ingestion: live API plus cached fixtures for offline runs."""
from __future__ import annotations

import json
import urllib.parse
import urllib.request
from pathlib import Path

from ..config import AGENCIES, FIXTURES, FR_API

FIELDS = [
    "title", "type", "abstract", "document_number", "publication_date", "effective_on",
    "agencies", "html_url", "raw_text_url", "citation", "significant", "action",
]


def _get(url: str, timeout: int = 30) -> str:
    req = urllib.request.Request(url, headers={"User-Agent": "regdelta/0.1 (compliance research)"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read().decode("utf-8", "ignore")


def fetch_documents(days: int = 120, per_agency: int = 20, agencies: list[str] | None = None) -> list[dict]:
    from datetime import date, timedelta

    start = (date.today() - timedelta(days=days)).isoformat()
    docs: dict[str, dict] = {}
    for agency in agencies or list(AGENCIES):
        params = [
            ("per_page", str(per_agency)),
            ("order", "newest"),
            ("conditions[agencies][]", agency),
            ("conditions[type][]", "RULE"),
            ("conditions[type][]", "PRORULE"),
            ("conditions[publication_date][gte]", start),
        ] + [("fields[]", f) for f in FIELDS]
        url = FR_API + "?" + urllib.parse.urlencode(params)
        try:
            payload = json.loads(_get(url))
        except Exception as exc:  # network or API failure: skip this agency, keep the rest
            print(f"  ! {agency}: {exc}")
            continue
        for d in payload.get("results", []):
            d["agency"] = AGENCIES.get(agency, agency)
            d["source"] = "federal_register"
            docs[d["document_number"]] = d
    return sorted(docs.values(), key=lambda d: d.get("publication_date") or "", reverse=True)


def fetch_text(doc: dict, cache_dir: Path | None = None) -> str:
    cache_dir = cache_dir or (FIXTURES / "raw")
    cache_dir.mkdir(parents=True, exist_ok=True)
    cached = cache_dir / f"{doc['document_number']}.txt"
    if cached.exists():
        return cached.read_text(encoding="utf-8", errors="ignore")
    url = doc.get("raw_text_url")
    if not url:
        return doc.get("abstract") or ""
    try:
        text = _get(url)
    except Exception:
        return doc.get("abstract") or ""
    cached.write_text(text, encoding="utf-8")
    return text


def load_fixture() -> list[dict]:
    path = FIXTURES / "federal_register_sample.json"
    if not path.exists():
        return []
    docs = json.loads(path.read_text(encoding="utf-8"))
    for d in docs:
        d.setdefault("source", "federal_register")
        if not d.get("agency"):
            ag = d.get("agencies") or []
            if ag:
                d["agency"] = ag[0].get("abbreviation") or ag[0].get("name", "")
    return docs
