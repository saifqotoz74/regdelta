"""Deterministic extraction of what a rule actually changes.

Everything here is rule-based and inspectable: no model calls, no black box.
Each extractor returns plain dicts that are stored verbatim, so an analyst can
always see the sentence a finding came from.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

from .config import AREAS
from .text import normalize, paragraphs, split_regulatory_text, split_sentences

MONTHS = ("January|February|March|April|May|June|July|August|September|October|November|December")

PROHIBITION = re.compile(r"\b(may not|must not|shall not|is prohibited|are prohibited|prohibited from)\b", re.I)
REQUIREMENT = re.compile(r"\b(must|shall|is required to|are required to|required to|will be required to)\b", re.I)
DISCLOSURE = re.compile(r"\b(disclose|disclosure|notice|notify|inform|provide (?:a )?copy|deliver)\b", re.I)
RECORDS = re.compile(r"\b(retain|retention|maintain (?:a )?record|recordkeeping|keep records|preserve)\b", re.I)
REPORTING = re.compile(r"\b(report|file|submit|furnish|reporting)\b", re.I)
GOVERNANCE = re.compile(r"\b(board of directors|senior management|policies and procedures|audit committee|oversight)\b", re.I)
DEADLINE = re.compile(r"\b(no later than|within \d+ (?:calendar |business )?days|by (?:the )?(?:close of business )?" + MONTHS + r"\s+\d{1,2},?\s+\d{4})\b", re.I)

AMEND_VERB = re.compile(
    r"\b(amend(?:s|ed|ing)?|revis(?:e|es|ed|ing)|add(?:s|ed|ing)?|remov(?:e|es|ed|ing)|delet(?:e|es|ed|ing)|replace[sd]?)\b",
    re.I,
)
CFR_REF = re.compile(
    r"(?:12\s+CFR\s+(?:part\s+)?|part\s+|§+\s*|sec\.?\s*|section\s+)(\d{2,4})(?:\.(\d{1,4}))?",
    re.I,
)
INSTRUCTION_NO = re.compile(r"^(\d{1,3})\.\s+")

AMOUNT = re.compile(r"\$\s*(\d[\d,]*(?:\.\d+)?)\s*(million|billion|thousand)?", re.I)
THRESHOLD_PAIR = re.compile(
    r"\$\s*(\d[\d,]*(?:\.\d+)?)\s*(million|billion|thousand)?\s*(?:to|from)\s*"
    r"\$\s*(\d[\d,]*(?:\.\d+)?)\s*(million|billion|thousand)?",
    re.I,
)

EFFECTIVE = re.compile(r"effective\s+(?:on\s+|as of\s+)?(" + MONTHS + r")\s+(\d{1,2}),?\s+(\d{4})", re.I)
COMPLIANCE = re.compile(
    r"(?:compliance date|must comply|applicable (?:on|as of)|becomes? applicable)[^.]{0,120}?("
    + MONTHS + r")\s+(\d{1,2}),?\s+(\d{4})",
    re.I,
)
DAYS_REQ = re.compile(r"within\s+(\d{1,3})\s+(calendar\s+|business\s+)?days", re.I)

# Preamble discussion that is not an operative requirement.
ACTOR = re.compile(
    r"\b(banks?|institutions?|covered (?:persons?|financial institutions?)|creditors?|"
    r"depositor|financial institutions?|service providers?|participants?)\b",
    re.I,
)

DISCUSSION = re.compile(
    r"\b(commenters?|we propose|the (?:Bureau|Board|agencies|agency|Department) (?:believes|proposes|expects)|"
    r"in the proposed rule|this proposal|the proposal would|as proposed|the NPRM)\b",
    re.I,
)


@dataclass
class Obligation:
    idx: int
    text: str
    kind: str
    citation: str
    in_regulatory_text: bool
    areas: list[str] = field(default_factory=list)
    days: int | None = None
    amounts: list[str] = field(default_factory=list)


def classify_areas(text: str) -> list[tuple[str, list[str]]]:
    """Return (area_key, matched keywords) sorted by number of hits."""
    low = text.lower()
    hits: list[tuple[str, list[str]]] = []
    for key, meta in AREAS.items():
        matched = []
        for kw in meta["keywords"]:
            pattern = r"(?<![a-z])" + re.escape(kw.lower()) + r"(?![a-z])"
            if re.search(pattern, low):
                matched.append(kw)
        if matched:
            hits.append((key, matched))
    hits.sort(key=lambda kv: -len(kv[1]))
    return hits


def obligation_kind(sentence: str) -> str | None:
    if PROHIBITION.search(sentence):
        return "prohibition"
    if REQUIREMENT.search(sentence):
        if RECORDS.search(sentence):
            return "recordkeeping"
        if REPORTING.search(sentence):
            return "reporting"
        if DISCLOSURE.search(sentence):
            return "disclosure"
        if GOVERNANCE.search(sentence):
            return "governance"
        return "requirement"
    if DEADLINE.search(sentence) and re.search(r"\b(will|shall|must|is to)\b", sentence, re.I):
        return "deadline"
    return None


def _citation_for(heading: str, part: str | None) -> str:
    heading = heading.strip()
    if re.search(r"\[\[Page|FR Doc|BILLING CODE|^\d+$", heading):
        heading = ""
    if heading:
        return heading
    if part:
        return f"12 CFR part {part}"
    return "rule text"


FRAGMENT = re.compile(r"^(?:\(?\w{1,3}\)?[.)]|\d{1,3}\.|[a-z]|\W)")


def _is_operative_sentence(sent: str) -> bool:
    """Reject list fragments and mid-sentence starts picked up from tables."""
    sent = sent.strip()
    if len(sent) < 70 or len(sent) > 1200:
        return False
    if FRAGMENT.match(sent):
        return False
    if not sent[0].isupper():
        return False
    if sent.endswith(",") or sent.endswith("--") or sent.endswith("-"):
        return False
    return True


def extract_obligations(text: str, max_obligations: int = 120) -> list[Obligation]:
    preamble, regulatory = split_regulatory_text(text)
    chunks: list[tuple[str, bool]] = [(preamble, False), (regulatory, True)]
    out: list[Obligation] = []
    idx = 0
    for chunk, is_reg in chunks:
        if not chunk:
            continue
        heading = ""
        part = None
        for para in paragraphs(chunk):
            m = re.match(r"^(?:12\s+CFR\s+)?part\s+(\d{2,4})\b", para, re.I)
            if m:
                part = m.group(1)
            if (
                len(para) < 110
                and not para.endswith(".")
                and not para.endswith(";")
                and not re.search(r"\[\[Page|^\[|FR Doc|^\d+$|BILLING CODE|^VerDate", para)
                and not re.search(r"\.\s", para)
                and (para[:1].isupper() or para[:1].isdigit() or para[:1] in "(§")
            ):
                heading = para
                continue
            for sent in split_sentences(para):
                if DISCUSSION.search(sent) or sent.startswith("\\"):
                    continue
                if not _is_operative_sentence(sent):
                    continue
                kind = obligation_kind(sent)
                if not kind:
                    continue
                if not is_reg:
                    if len([o for o in out if not o.in_regulatory_text]) >= 20:
                        continue
                    if not ACTOR.search(sent):
                        continue
                areas = [a for a, _ in classify_areas(sent)]
                days = DAYS_REQ.search(sent)
                amounts = [m.group(0).strip() for m in AMOUNT.finditer(sent)]
                idx += 1
                out.append(
                    Obligation(
                        idx=idx,
                        text=sent.strip(),
                        kind=kind,
                        citation=_citation_for(heading, part),
                        in_regulatory_text=is_reg,
                        areas=areas,
                        days=int(days.group(1)) if days else None,
                        amounts=amounts,
                    )
                )
                if len(out) >= max_obligations:
                    return out
    return out


def extract_amendments(text: str) -> list[dict]:
    """Pull 'amends/revises/adds ... § x.y ... to read as follows' instructions."""
    _, regulatory = split_regulatory_text(text)
    body = regulatory or text
    paras = paragraphs(body)
    out: list[dict] = []
    for i, para in enumerate(paras):
        if not AMEND_VERB.search(para):
            continue
        ref = CFR_REF.search(para)
        if not ref:
            continue
        if re.search(r"as set forth (?:below|in this)", para, re.I):
            continue
        verb = AMEND_VERB.search(para).group(1).lower()
        if verb.startswith(("revis", "replace")):
            action = "revise"
        elif verb.startswith("add"):
            action = "add"
        elif verb.startswith(("remov", "delet")):
            action = "remove"
        else:
            action = "amend"
        new_text = ""
        if re.search(r"to read as follows", para, re.I) and i + 1 < len(paras):
            new_text = paras[i + 1][:1200]
        out.append(
            {
                "part": ref.group(1),
                "section": f"{ref.group(1)}.{ref.group(2)}" if ref.group(2) else ref.group(1),
                "action": action,
                "instruction": para[:600],
                "new_text": new_text,
                "amounts": [m.group(0).strip() for m in AMOUNT.finditer(para + " " + new_text)],
            }
        )
    # de-duplicate on (section, action, instruction prefix)
    seen = set()
    uniq = []
    for a in out:
        key = (a["section"], a["action"], a["instruction"][:80])
        if key in seen:
            continue
        seen.add(key)
        uniq.append(a)
    return uniq


def _to_amount(num: str, unit: str | None) -> tuple[float, str]:
    value = float(num.replace(",", ""))
    unit = (unit or "").lower()
    mult = {"thousand": 1_000, "million": 1_000_000, "billion": 1_000_000_000}.get(unit, 1)
    return value * mult, unit or ""


def extract_thresholds(text: str) -> list[dict]:
    """Currency thresholds that a rule moves from one value to another."""
    out = []
    for m in THRESHOLD_PAIR.finditer(text):
        sentence = _sentence_around(text, m.start())
        if DISCUSSION.search(sentence):
            continue
        a_val, a_unit = _to_amount(m.group(1), m.group(2))
        b_val, b_unit = _to_amount(m.group(3), m.group(4))
        a_label = ("$%s %s" % (m.group(1), m.group(2) or "")).strip()
        b_label = ("$%s %s" % (m.group(3), m.group(4) or "")).strip()
        # "adjusted to $B from $A" reads B first; "from $A to $B" reads A first.
        segment = m.group(0)
        to_first = bool(re.match(r"\$[\d,.]+\s*\w*\s*from\b", segment, re.I))
        if to_first:
            from_amount, to_amount, from_label, to_label = b_val, a_val, b_label, a_label
        else:
            from_amount, to_amount, from_label, to_label = a_val, b_val, a_label, b_label
        out.append(
            {
                "from_amount": from_amount,
                "from_label": from_label,
                "to_amount": to_amount,
                "to_label": to_label,
                "text": sentence[:400],
            }
        )
    return out


def _sentence_around(text: str, pos: int) -> str:
    start = max(text.rfind(". ", 0, pos), text.rfind("\n", 0, pos))
    end = text.find(". ", pos)
    if end == -1:
        end = min(len(text), pos + 400)
    return text[start + 1 : end + 1].strip()


def extract_dates(text: str) -> dict:
    eff = EFFECTIVE.search(text)
    comp = COMPLIANCE.search(text)
    return {
        "effective": f"{eff.group(1)} {eff.group(2)}, {eff.group(3)}" if eff else None,
        "compliance": f"{comp.group(1)} {comp.group(2)}, {comp.group(3)}" if comp else None,
    }


def severity_for(doc: dict, obligations: list[Obligation], amendments: list[dict], thresholds: list[dict]) -> str:
    """A rule's operational weight, from what it changes rather than its title."""
    reg_obligations = [o for o in obligations if o.in_regulatory_text]
    score = 0
    if doc.get("type") == "Rule":
        score += 2
    if thresholds:
        score += 2
    if amendments:
        score += min(3, len(amendments))
    if any(o.kind in ("prohibition", "recordkeeping", "reporting") for o in reg_obligations):
        score += 2
    if doc.get("significant"):
        score += 1
    if score >= 7:
        return "critical"
    if score >= 5:
        return "high"
    if score >= 3:
        return "medium"
    return "low"


def analyse(raw_text: str, doc: dict) -> dict:
    text = normalize(raw_text)
    obligations = extract_obligations(text)
    amendments = extract_amendments(text)
    thresholds = extract_thresholds(text)
    dates = extract_dates(text)
    areas = classify_areas(text)
    summary_areas = [a for a, hits in areas if len(hits) >= 2][:5] or [a for a, hits in areas[:1]]
    return {
        "text": text,
        "obligations": [o.__dict__ for o in obligations],
        "amendments": amendments,
        "thresholds": thresholds,
        "dates": dates,
        "areas": summary_areas,
        "area_hits": {a: hits for a, hits in areas},
        "severity": severity_for(doc, obligations, amendments, thresholds),
    }
