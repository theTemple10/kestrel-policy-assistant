from pathlib import Path

import pytest

from app.citations import verify_quote
from app.ingest import load_corpus, split_sentences

POLICIES = Path(__file__).resolve().parent.parent / "policies"

EXPECTED_SECTIONS = {
    "01_annual_leave_policy": ["1", "2", "3", "4", "5", "6"],
    "02_sick_leave_policy": ["1", "2", "3", "4", "5"],
    "03_remote_and_hybrid_work_policy": ["1", "2", "3", "4"],
    "04_business_travel_policy": ["1", "2", "3", "4", "5", "6"],
    "05_expense_reimbursement_policy": ["1", "2", "3", "4", "5"],
    "06_it_equipment_and_security_policy": ["1", "2", "3", "4", "5"],
    "07_learning_and_development_policy": ["1", "2", "3", "4"],
    "08_parental_leave_policy": ["1", "2", "3", "4", "5"],
    "09_code_of_conduct_gifts_policy": ["1", "2", "3", "4"],
    "10_working_hours_and_overtime_policy": ["1", "2", "3", "4"],
}


@pytest.fixture(scope="module")
def corpus():
    return load_corpus(POLICIES)


def test_ten_documents_with_ids_without_extension(corpus):
    assert sorted(corpus.documents) == sorted(EXPECTED_SECTIONS)
    for doc_id in corpus.documents:
        assert not doc_id.endswith(".md")


def test_expected_section_numbers(corpus):
    for doc_id, numbers in EXPECTED_SECTIONS.items():
        assert [s.number for s in corpus.documents[doc_id].sections] == numbers


def test_metadata_parsed(corpus):
    doc = corpus.documents["04_business_travel_policy"]
    assert doc.title == "Business Travel Policy"
    assert doc.policy_code == "FIN-03"
    assert all(d.policy_code for d in corpus.documents.values())


def test_preamble_is_not_a_section(corpus):
    for s in corpus.sections:
        assert "FICTIONAL DOCUMENT" not in s.body_raw
        assert "Kestrel Nova Ltd ·" not in s.body_raw


def test_every_unit_verifies_against_its_source_file(corpus):
    """Core invariant: every evidence unit is a valid citation quote."""
    assert len(corpus.units) > 50
    for unit in corpus.units.values():
        raw = corpus.documents[unit.doc_id].path.read_text(encoding="utf-8")
        assert verify_quote(unit.text, raw), unit
        # Stronger: the unit is a literal substring of the file (no normalisation needed).
        assert unit.text in raw, unit


def test_no_empty_units_and_stable_ids(corpus):
    for uid, unit in corpus.units.items():
        assert unit.text.strip()
        docnum, section, n = uid.split("-")
        assert unit.doc_id.startswith(docnum + "_")
        assert unit.section == section
        assert int(n) >= 1
    assert corpus.units["04-4-1"].text == "Domestic hotels: maximum **NGN 80,000 per night**."


def test_bullets_lose_marker(corpus):
    assert not any(u.text.startswith("- ") for u in corpus.units.values())


def test_sentence_split_keeps_eg_and_emails():
    text = (
        "Report it to IT Support (it-support@kestrelnova.example) **within 24 hours**. "
        "IT will lock it, e.g. remotely. Claims below NGN 5,000 are fine."
    )
    assert split_sentences(text) == [
        "Report it to IT Support (it-support@kestrelnova.example) **within 24 hours**.",
        "IT will lock it, e.g. remotely.",
        "Claims below NGN 5,000 are fine.",
    ]


def test_paragraph_split_into_sentences(corpus):
    texts = [u.text for u in corpus.documents["06_it_equipment_and_security_policy"].sections[1].units]
    assert len(texts) == 3
    assert texts[0].startswith("Report a lost or stolen device")
    assert texts[2].startswith("Theft must also be reported")
