"""Text normalisation for Federal Register raw documents and policy markdown."""
from __future__ import annotations

import html
import re

_TAG = re.compile(r"<[^>]+>")
_DROP_LINE = re.compile(
    r"^(\[Federal Register Volume|\[FR Doc|\[Rules and Regulations|\[Proposed Rules|"
    r"From the Federal Register Online|={10,}|-{10,})$"
)
_HEADING = re.compile(
    r"^(PART\s+\d+|§+\s*[\d\.]+|Section\s+[\d\.]+\w*|Supplement I|[A-Z]\.\s+[A-Z]|"
    r"[A-Z][A-Za-z ]{2,60}--[A-Z]|\d+\.\s+[A-Z])"
)


def strip_html(raw: str) -> str:
    if "<" in raw and ">" in raw:
        raw = re.sub(r"(?is)<(script|style)\b.*?</\1>", " ", raw)
        raw = _TAG.sub(" ", raw)
        raw = html.unescape(raw)
    return raw


def normalize(raw: str) -> str:
    """Turn a raw Federal Register text file into clean paragraphs."""
    text = strip_html(raw).replace("\r\n", "\n").replace("\r", "\n")
    text = re.sub(r"-\n(?=[a-z])", "", text)          # join hyphenated line breaks
    text = re.sub(r"[ \t]+", " ", text)
    lines = [ln.strip() for ln in text.split("\n")]

    out: list[str] = []
    buf: list[str] = []
    for ln in lines:
        if not ln or _DROP_LINE.match(ln):
            if buf:
                out.append(" ".join(buf))
                buf = []
            continue
        if _looks_like_heading(ln):
            if buf:
                out.append(" ".join(buf))
                buf = []
            out.append(ln)
        else:
            buf.append(ln)
    if buf:
        out.append(" ".join(buf))
    cleaned = "\n".join(out)
    cleaned = re.sub(r"\n{2,}", "\n", cleaned)
    return cleaned.strip()


def _looks_like_heading(line: str) -> bool:
    if len(line) > 110 or line.endswith(","):
        return False
    if line.isupper() and len(line) > 3:
        return True
    return bool(_HEADING.match(line))


_SENT = re.compile(r"(?<=[.!?])\s+(?=[A-Z(\u201c\"])")


def split_sentences(paragraph: str) -> list[str]:
    parts = [p.strip() for p in _SENT.split(paragraph) if p.strip()]
    return [p for p in parts if len(p) > 25]


def split_regulatory_text(text: str) -> tuple[str, str]:
    """Split the preamble from the amendatory text.

    Final rules carry a long preamble (discussion) and then the regulatory text
    that actually amends the CFR. Obligations are far more reliable in the
    second half, so callers can prefer it.
    """
    for marker in ("Authority and Issuance", "List of Subjects in", "PART "):
        idx = text.find(marker)
        if idx > 0:
            return text[:idx], text[idx:]
    return text, ""


def paragraphs(text: str) -> list[str]:
    return [p.strip() for p in text.split("\n") if p.strip()]
