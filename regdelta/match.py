"""Impact scoring: which internal policy section does a rule touch, and why."""
from __future__ import annotations

import re

from .config import AREAS, LOW_SPECIFICITY
from .db import uj

PART_RE = re.compile(r"(?:12\s+CFR\s+part\s+|part\s+)(\d{3,4})", re.I)
REGULATION_RE = re.compile(r"regulation\s+([a-z]{1,2})\b", re.I)


def section_text(section) -> str:
    return f"{section['heading']}. {section['body']}"


def _amount_patterns(amount: float) -> list[str]:
    patterns = []
    whole = int(amount)
    patterns.append(re.escape(f"${whole:,}"))
    patterns.append(re.escape(f"${whole}"))
    for unit, div in (("million", 1_000_000), ("billion", 1_000_000_000)):
        if amount >= div:
            value = amount / div
            val = str(int(value)) if value == int(value) else f"{value:g}"
            patterns.append(re.escape(f"${val} {unit}"))
            patterns.append(re.escape(f"${val}{unit}"))
            patterns.append(re.escape(f"{val} {unit}"))
    return patterns


def find_amount_match(text: str, amount: float) -> str | None:
    for pat in _amount_patterns(amount):
        m = re.search(pat, text, re.I)
        if m:
            return m.group(0)
    return None


def score_section(section, doc_ctx: dict) -> dict:
    body = section_text(section)
    low = body.lower()
    tags = set(uj(section["tags"], []) or [])
    doc_areas = set(doc_ctx.get("areas") or [])
    signals: list[dict] = []
    score = 0.0

    area_hits = sorted(tags & doc_areas)
    if area_hits:
        specificity = sum(0.35 if a in LOW_SPECIFICITY else 1.0 for a in area_hits) / max(1, len(area_hits))
        weight = 0.55 * specificity * min(1.0, len(area_hits) / max(1, len(doc_areas)))
        score += weight
        signals.append(
            {
                "type": "area",
                "weight": round(weight, 3),
                "detail": "shared compliance areas: " + ", ".join(AREAS[a]["label"] for a in area_hits),
            }
        )

    keyword_hits = []
    for area in doc_areas:
        for kw in AREAS.get(area, {}).get("keywords", []):
            if re.search(r"(?<![a-z])" + re.escape(kw.lower()) + r"(?![a-z])", low):
                keyword_hits.append(kw)
    if keyword_hits:
        weight = min(0.20, 0.05 * len(keyword_hits))
        score += weight
        signals.append(
            {
                "type": "keywords",
                "weight": round(weight, 3),
                "detail": "policy language matches rule terms: " + ", ".join(sorted(set(keyword_hits))[:6]),
            }
        )

    cfr_hits = []
    for part in doc_ctx.get("cfr_parts", []):
        if re.search(r"(?:part\s+|§\s*)" + re.escape(part) + r"\b", body, re.I):
            cfr_hits.append(part)
    for reg in doc_ctx.get("regulations", []):
        if re.search(r"regulation\s+" + re.escape(reg) + r"\b", body, re.I):
            cfr_hits.append(f"Regulation {reg.upper()}")
    if cfr_hits:
        weight = min(0.15, 0.10 * len(cfr_hits))
        score += weight
        signals.append(
            {"type": "citation", "weight": round(weight, 3), "detail": "policy cites " + ", ".join(sorted(set(cfr_hits)))}
        )

    for threshold in doc_ctx.get("thresholds", []):
        matched = find_amount_match(body, threshold["from_amount"])
        if matched:
            weight = 0.35
            score += weight
            signals.append(
                {
                    "type": "threshold",
                    "weight": weight,
                    "detail": f"policy still states {matched}; the rule changes it to {threshold['to_label']}",
                    "matched_text": matched,
                    "from_amount": threshold["from_amount"],
                    "to_amount": threshold["to_amount"],
                    "to_label": threshold["to_label"],
                }
            )
            break

    confidence = "low"
    if any(s["type"] == "threshold" for s in signals):
        confidence = "high"
    elif area_hits and cfr_hits:
        confidence = "high"
    elif area_hits and keyword_hits:
        confidence = "medium"
    elif area_hits:
        confidence = "medium"

    return {"score": round(min(1.0, score), 3), "signals": signals, "confidence": confidence}


def rationale_text(signals: list[dict], doc: dict) -> str:
    parts = [s["detail"] for s in signals]
    if not parts:
        return "No direct overlap found; review manually."
    return f"{doc['doc_number']} ({doc.get('agency') or 'agency'}): " + "; ".join(parts) + "."


def build_doc_context(doc_row, obligations, amendments, thresholds) -> dict:
    areas = set(uj(doc_row["areas"], []) or [])
    for ob in obligations:
        for a in uj(ob["areas"], []) or []:
            areas.add(a)
    parts = {a["part"] for a in amendments if a.get("part")}
    for a in amendments:
        parts.update(PART_RE.findall(a.get("instruction", "")))
    regs = {m.group(1).lower() for m in REGULATION_RE.finditer((doc_row["title"] or "") + " " + (doc_row["abstract"] or ""))}
    return {
        "areas": sorted(areas),
        "cfr_parts": sorted(parts),
        "regulations": sorted(regs),
        "thresholds": [dict(t) for t in thresholds],
    }
