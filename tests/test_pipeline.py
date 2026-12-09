import pytest

from app.llm import FakeLLM, LLMBadOutput, LLMNotConfigured, LLMRateLimited, LLMUnavailable
from app.pipeline import Pipeline, clean_answer, parse_llm_output
from app.schemas import REFUSAL_ANSWER

PATERNITY = "How much paternity leave do I get?"


def test_gate_refuses_off_topic_without_calling_llm(make_pipeline, index, settings):
    q = "zxqv blorptang quuxifer"
    assert float(index.dense_scores(q).max()) < settings.min_dense_score
    llm = FakeLLM()
    res = make_pipeline(llm).ask(q)
    assert llm.call_count == 0
    assert res.response.answered is False
    assert res.response.citations == []
    assert res.response.answer == REFUSAL_ANSWER
    assert res.gate["passed"] is False


def test_answer_with_citation_built_from_source(make_pipeline):
    def responder(q, ids, i):
        assert "08-2-1" in ids
        return {"answerable": True, "answer": "You get 10 working days [08-2-1].", "evidence_ids": ["08-2-1"]}

    res = make_pipeline(FakeLLM(responder)).ask(PATERNITY)
    r = res.response
    assert r.answered is True
    assert r.answer == "You get 10 working days."  # evidence IDs stripped from the text
    assert [(c.doc_id, c.section) for c in r.citations] == [("08_parental_leave_policy", "2")]
    assert r.citations[0].quote.startswith("Fathers and partners receive **10 working days**")


def test_llm_refusal_layer2(make_pipeline):
    llm = FakeLLM(lambda q, ids, i: {"answerable": False, "answer": "", "evidence_ids": []})
    res = make_pipeline(llm).ask(PATERNITY)
    assert res.response.answered is False and res.response.citations == []
    assert llm.call_count == 1


def test_hallucinated_ids_retry_then_refuse(make_pipeline):
    llm = FakeLLM(lambda q, ids, i: {"answerable": True, "answer": "Ten days.", "evidence_ids": ["99-1-1"]})
    res = make_pipeline(llm).ask(PATERNITY)
    assert llm.call_count == 2  # one corrective retry
    assert res.response.answered is False
    assert res.response.answer == REFUSAL_ANSWER
    assert "99-1-1" in res.dropped_ids


def test_hallucinated_ids_corrected_on_retry(make_pipeline):
    def responder(q, ids, i):
        return {"answerable": True, "answer": "Ten days.", "evidence_ids": ["bogus"] if i == 0 else ["08-2-1"]}

    res = make_pipeline(FakeLLM(responder)).ask(PATERNITY)
    assert res.response.answered is True
    assert len(res.response.citations) == 1


def test_real_id_outside_context_is_dropped(make_pipeline):
    # 06-3-1 exists in the corpus but is not retrieved for a paternity question.
    def responder(q, ids, i):
        assert "06-3-1" not in ids
        return {"answerable": True, "answer": "Ten days.", "evidence_ids": ["08-2-1", "06-3-1"]}

    res = make_pipeline(FakeLLM(responder)).ask(PATERNITY)
    assert [c.section for c in res.response.citations] == ["2"]
    assert res.dropped_ids == ["06-3-1"]


def test_partial_answer_path(make_pipeline):
    answer = "You get 10 working days of paternity leave. The policies do not cover nanny costs."
    llm = FakeLLM(lambda q, ids, i: {"answerable": True, "answer": answer, "evidence_ids": ["08-2-1"]})
    res = make_pipeline(llm).ask("How many paternity days do I get, and does the company pay for a nanny?")
    assert res.response.answered is True
    assert res.response.answer == answer
    assert len(res.response.citations) == 1


def test_citations_deduped_and_capped(make_pipeline):
    def responder(q, ids, i):
        return {"answerable": True, "answer": "Many facts.", "evidence_ids": [ids[0], ids[0]] + ids}

    res = make_pipeline(FakeLLM(responder)).ask("Summarise the annual leave and sick leave rules.")
    cites = res.response.citations
    assert len(cites) == 6
    assert len({(c.doc_id, c.section, c.quote) for c in cites}) == 6


def test_invalid_json_retried_once_then_succeeds(make_pipeline):
    def responder(q, ids, i):
        return "not json" if i == 0 else {"answerable": True, "answer": "Ten days.", "evidence_ids": ["08-2-1"]}

    llm = FakeLLM(responder)
    res = make_pipeline(llm).ask(PATERNITY)
    assert llm.call_count == 2 and res.response.answered is True


def test_invalid_json_twice_raises(make_pipeline):
    with pytest.raises(LLMBadOutput):
        make_pipeline(FakeLLM(lambda q, ids, i: "{oops")).ask(PATERNITY)


@pytest.mark.parametrize("exc", [LLMUnavailable("timeout"), LLMRateLimited("429", retry_after=None)])
def test_provider_errors_propagate(make_pipeline, exc):
    with pytest.raises(type(exc)):
        make_pipeline(FakeLLM(lambda q, ids, i: exc)).ask(PATERNITY)


def test_rate_limit_retry_when_it_fits_budget(make_pipeline):
    def responder(q, ids, i):
        if i == 0:
            return LLMRateLimited("429", retry_after=0.01)
        return {"answerable": True, "answer": "Ten days.", "evidence_ids": ["08-2-1"]}

    llm = FakeLLM(responder)
    assert make_pipeline(llm).ask(PATERNITY).response.answered is True
    assert llm.call_count == 2


def test_rate_limit_not_retried_beyond_budget(make_pipeline):
    llm = FakeLLM(lambda q, ids, i: LLMRateLimited("429", retry_after=999))
    with pytest.raises(LLMRateLimited):
        make_pipeline(llm).ask(PATERNITY)
    assert llm.call_count == 1


def test_missing_llm_raises_not_configured(settings, corpus, index):
    with pytest.raises(LLMNotConfigured) as e:
        Pipeline(settings, corpus, index, None).ask(PATERNITY)
    assert e.value.public_message == "LLM provider not configured: set GROQ_API_KEY"


@pytest.mark.parametrize(
    "raw",
    ['{"answerable": true, "answer": "", "evidence_ids": ["01-1-1"]}', "[1,2]", '{"answer": "x"}'],
)
def test_parse_rejects_bad_shapes(raw):
    with pytest.raises(LLMBadOutput):
        parse_llm_output(raw)


def test_parse_accepts_fenced_json():
    out = parse_llm_output('```json\n{"answerable": false, "answer": "", "evidence_ids": []}\n```')
    assert out.answerable is False


def test_clean_answer_normalises_typography_and_ids():
    raw = "Up to 5\u2011day carry\u2011over, NGN\u202f400,000 [01-5-1]."
    assert clean_answer(raw) == "Up to 5-day carry-over, NGN 400,000."
