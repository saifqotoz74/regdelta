from regdelta.extract import analyse, extract_amendments, extract_obligations, extract_thresholds
from regdelta.text import normalize

HMDA = open("fixtures/raw/2026-26085.txt", encoding="utf-8").read()


def test_normalize_strips_markup_and_unwraps():
    text = normalize("<html><body><pre>The Bureau\namends Regulation C.\n</pre></body></html>")
    assert "<" not in text
    assert "The Bureau amends Regulation C." in text


def test_threshold_direction_is_to_from():
    thresholds = extract_thresholds(normalize(HMDA))
    assert thresholds, "expected the asset-size threshold pair"
    top = thresholds[0]
    assert top["from_amount"] == 59_000_000
    assert top["to_amount"] == 61_000_000


def test_threshold_from_to_order_also_parses():
    text = "The exemption is increased from $10 million to $12 million for the 2027 year."
    thresholds = extract_thresholds(text)
    assert thresholds[0]["from_amount"] == 10_000_000
    assert thresholds[0]["to_amount"] == 12_000_000


def test_amendments_are_extracted():
    amendments = extract_amendments(normalize(HMDA))
    assert any(a["section"].startswith("1003") for a in amendments)


def test_obligations_have_kind_and_citation():
    result = analyse(HMDA, {"type": "Rule", "title": "HMDA", "document_number": "2026-26085"})
    assert result["obligations"]
    kinds = {o["kind"] for o in result["obligations"]}
    assert kinds & {"requirement", "prohibition", "recordkeeping", "reporting", "disclosure"}
    assert all(o["text"] for o in result["obligations"])


def test_discussion_is_not_treated_as_obligation():
    text = (
        "PART 1003--HOME MORTGAGE DISCLOSURE\n"
        "One commenter stated that institutions must retain records forever. "
        "The Bureau believes institutions must do more work here. "
        "A financial institution must retain the record for three years after the report year."
    )
    obligations = extract_obligations(text)
    texts = " ".join(o.text for o in obligations)
    assert "commenter" not in texts
    assert "Bureau believes" not in texts
