"""Draft a concrete amendment for an impacted policy section.

The draft is deliberately literal: it either replaces a stale threshold with
the new one, or appends the operative obligation with its citation. An analyst
edits and approves it; nothing is applied automatically.
"""
from __future__ import annotations

import difflib
import re

from .match import find_amount_match

MAX_CLAUSE = 700


def _clean(text: str) -> str:
    text = re.sub(r"\s+", " ", text or "").strip()
    return text


def _format_amount(value: float) -> str:
    if value >= 1_000_000_000:
        return f"${value / 1_000_000_000:g} billion"
    if value >= 1_000_000:
        return f"${value / 1_000_000:g} million"
    return f"${value:,.0f}"


def draft_threshold_amendment(section, signal: dict, doc: dict) -> dict:
    body = section["body"]
    matched = signal["matched_text"]
    new_label = _format_amount(signal["to_amount"])
    after = re.sub(re.escape(matched), new_label, body, count=1, flags=re.I)
    rationale = (
        f"{doc['doc_number']} moves this threshold from {_format_amount(signal['from_amount'])} "
        f"to {new_label}. The policy still states {matched}."
    )
    return {
        "kind": "threshold",
        "title": f"Update threshold in §{section['number']} ({matched} → {new_label})",
        "before_text": body,
        "after_text": after,
        "rationale": rationale,
        "confidence": "high",
    }


def draft_clause_amendment(section, obligations, doc: dict, effective: str | None) -> dict | None:
    if not obligations:
        return None
    best = sorted(
        obligations,
        key=lambda o: (o.get("in_regulatory_text", 0), len(o.get("text") or "")),
        reverse=True,
    )[0]
    text = _clean(best["text"])[:MAX_CLAUSE]
    citation = best.get("citation") or f"12 CFR"
    stamp = f" (Effective {effective})" if effective else ""
    clause = (
        f"\n\n{section['number']}.{int(section.get('order_idx', 0)) + 1} "
        f"Rule update{stamp}. {text} Source: {doc['doc_number']}, {citation}."
    )
    after = section["body"].rstrip() + clause
    label = best["kind"] if best["kind"] != "requirement" else "compliance"
    rationale = (
        f"{doc['doc_number']} states an operative {label} requirement that this section does not address. "
        f"Quoted from {citation}."
    )
    return {
        "kind": "clause",
        "title": f"Add {best['kind']} clause to §{section['number']}",
        "before_text": section["body"],
        "after_text": after,
        "rationale": rationale,
        "confidence": "medium",
    }


def draft_gap(doc: dict, area: str, obligations, effective: str | None) -> dict | None:
    if not obligations:
        return None
    best = sorted(obligations, key=lambda o: (o.get("in_regulatory_text", 0), len(o.get("text") or "")), reverse=True)[0]
    text = _clean(best["text"])[:MAX_CLAUSE]
    citation = best.get("citation") or "12 CFR"
    stamp = f" (Effective {effective})" if effective else ""
    after = (
        f"## 1.1 New requirement\n"
        f"This section is proposed to cover the {area.replace('_', ' ')} obligation introduced by "
        f"{doc['doc_number']}{stamp}. {text} Source: {citation}."
    )
    return {
        "kind": "gap",
        "title": f"No policy covers {area.replace('_', ' ')}; new section proposed",
        "before_text": "",
        "after_text": after,
        "rationale": (
            f"{doc['doc_number']} imposes a {best['kind']} requirement in an area no current policy section owns. "
            f"Quoted from {citation}."
        ),
        "confidence": "medium",
    }


def unified(before: str, after: str, path: str) -> str:
    b = (before or "").splitlines(keepends=True)
    a = (after or "").splitlines(keepends=True)
    if not b:
        b = ["\n"]
    if not a:
        a = ["\n"]
    diff = difflib.unified_diff(b, a, fromfile=f"a/{path}", tofile=f"b/{path}", n=2)
    out = "".join(diff)
    return out if out else "(no textual change)"
