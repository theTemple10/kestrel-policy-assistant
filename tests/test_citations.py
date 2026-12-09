from pathlib import Path

import pytest

from app.citations import build_citations, normalise, verify_quote
from app.ingest import load_corpus

POLICIES = Path(__file__).resolve().parent.parent / "policies"


@pytest.fixture(scope="module")
def corpus():
    return load_corpus(POLICIES)


@pytest.mark.parametrize(
    "raw,expected",
    [
        ("Domestic hotels: maximum **NGN 80,000 per night**.", "Domestic hotels: maximum NGN 80,000 per night."),
        ("- Up to **5 unused days**  may be\ncarried", "Up to 5 unused days may be carried"),
        ("## 4. Accommodation", "4. Accommodation"),
        ("  lots   of\t\tspace \n", "lots of space"),
        ("> quoted `code`", "quoted code"),
    ],
)
def test_normalise(raw, expected):
    assert normalise(raw) == expected


def test_normalise_keeps_inner_hyphens():
    assert normalise("Multi-factor and Wi-Fi") == "Multi-factor and Wi-Fi"


def test_verify_quote_true_and_false(corpus):
    raw = corpus.documents["04_business_travel_policy"].raw_text
    assert verify_quote("Domestic hotels: maximum NGN 80,000 per night.", raw)
    assert verify_quote("Domestic hotels: maximum **NGN 80,000 per night**.", raw)
    assert verify_quote("Domestic hotels:   maximum NGN 80,000\nper night", raw)
    assert not verify_quote("Domestic hotels: maximum NGN 90,000 per night.", raw)
    assert not verify_quote("", raw)
    assert not verify_quote("   ", raw)


def test_build_citations_uses_source_text(corpus):
    cites, dropped = build_citations(["04-4-1", "05-3-2"], corpus)
    assert dropped == []
    assert [(c.doc_id, c.section) for c in cites] == [
        ("04_business_travel_policy", "4"),
        ("05_expense_reimbursement_policy", "3"),
    ]
    assert cites[0].quote == "Domestic hotels: maximum **NGN 80,000 per night**."


def test_hallucinated_id_dropped(corpus):
    cites, dropped = build_citations(["04-4-1", "99-9-9", "04-4-77"], corpus)
    assert len(cites) == 1
    assert dropped == ["99-9-9", "04-4-77"]


def test_only_bad_ids_gives_no_citations(corpus):
    cites, dropped = build_citations(["nope", "12-1-1"], corpus)
    assert cites == []
    assert len(dropped) == 2


def test_dedupe_and_cap(corpus):
    ids = ["01-3-1", "01-3-1", "[01-3-2]"] + [u for u in list(corpus.units)[10:20]]
    cites, _ = build_citations(ids, corpus, max_citations=6)
    assert len(cites) == 6
    assert cites[0].quote == corpus.units["01-3-1"].text
    assert cites[1].quote == corpus.units["01-3-2"].text
