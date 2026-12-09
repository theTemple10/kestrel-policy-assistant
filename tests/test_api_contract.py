"""Contract tests against docs/API_CONTRACT.md (no network, FakeLLM)."""

import pytest

from app.llm import LLMRateLimited, LLMUnavailable
from app.schemas import REFUSAL_ANSWER

PATERNITY = "How much paternity leave do I get?"
CONTRACT_KEYS = {"question", "answered", "answer", "citations"}


def answering(q, ids, i):
    return {"answerable": True, "answer": "You get 10 working days.", "evidence_ids": ["08-2-1"]}


def refusing(q, ids, i):
    return {"answerable": False, "answer": "", "evidence_ids": []}


@pytest.fixture
def client(make_client):
    from app.llm import FakeLLM

    return make_client(FakeLLM(answering))


def assert_error(resp, status):
    assert resp.status_code == status, resp.text
    assert resp.headers["content-type"].startswith("application/json")
    body = resp.json()
    assert set(body) == {"error"} and isinstance(body["error"], str) and body["error"]


def test_health(client):
    r = client.get("/health")
    assert r.status_code == 200
    assert r.json() == {"status": "ok"}


@pytest.mark.parametrize(
    "payload",
    [{}, {"question": ""}, {"question": "   "}, {"question": "\n\t"}, {"question": "x" * 1001},
     {"question": 123}, {"question": None}, {"question": ["a"]}, {"q": PATERNITY}, ["question"], "question"],
)
def test_422_for_invalid_questions(client, payload):
    assert_error(client.post("/ask", json=payload), 422)


def test_422_for_invalid_json_body(client):
    r = client.post("/ask", content=b'{"question": "oops"', headers={"Content-Type": "application/json"})
    assert_error(r, 422)
    assert r.json()["error"] == "Invalid JSON body"


def test_422_for_empty_body(client):
    assert_error(client.post("/ask", content=b"", headers={"Content-Type": "application/json"}), 422)


def test_error_messages_are_short_and_specific(client):
    assert client.post("/ask", json={}).json() == {"error": "'question' is required"}
    assert client.post("/ask", json={"question": 123}).json() == {"error": "'question' must be a string"}
    assert "1000" in client.post("/ask", json={"question": "x" * 1001}).json()["error"]


def test_exactly_1000_chars_accepted(client):
    q = "Paternity leave? " + "x" * 983
    assert len(q) == 1000
    assert client.post("/ask", json={"question": q}).status_code == 200


def test_answered_shape(client):
    r = client.post("/ask", json={"question": PATERNITY})
    assert r.status_code == 200
    body = r.json()
    assert set(body) == CONTRACT_KEYS
    assert body["answered"] is True and isinstance(body["answer"], str) and body["answer"]
    assert len(body["citations"]) >= 1
    for c in body["citations"]:
        assert set(c) == {"doc_id", "section", "quote"}
        assert not c["doc_id"].endswith(".md")
        assert isinstance(c["section"], str) and c["section"].isdigit()
    assert body["citations"][0] == {
        "doc_id": "08_parental_leave_policy",
        "section": "2",
        "quote": "Fathers and partners receive **10 working days** of paternity leave at full pay.",
    }


def test_refused_shape(make_client):
    from app.llm import FakeLLM

    body = make_client(FakeLLM(refusing)).post("/ask", json={"question": "Can I bring my dog?"}).json()
    assert body == {"question": "Can I bring my dog?", "answered": False, "answer": REFUSAL_ANSWER, "citations": []}


@pytest.mark.parametrize("q", ["  How much paternity leave do I get?  ", "Paternité — 育児休暇?\n", "tabs\tand  spaces"])
def test_question_echoed_exactly(client, q):
    assert client.post("/ask", json={"question": q}).json()["question"] == q


def test_extra_request_fields_ignored(client):
    assert client.post("/ask", json={"question": PATERNITY, "debug": True}).status_code == 200


@pytest.mark.parametrize(
    "exc,msg",
    [
        (LLMUnavailable("timeout"), "LLM provider unavailable"),
        (LLMRateLimited("429", retry_after=None), "LLM provider rate-limited, try again"),
        (RuntimeError("boom"), "Internal server error"),
    ],
)
def test_provider_failure_is_500_never_200(make_client, exc, msg):
    from app.llm import FakeLLM

    r = make_client(FakeLLM(lambda q, ids, i: exc)).post("/ask", json={"question": PATERNITY})
    assert_error(r, 500)
    assert r.json() == {"error": msg}


def test_invalid_llm_json_twice_is_500(make_client):
    from app.llm import FakeLLM

    c = make_client(FakeLLM(lambda q, ids, i: "definitely not json"))
    r = c.post("/ask", json={"question": PATERNITY})
    assert_error(r, 500)
    assert c.fake_llm.call_count == 2


def test_missing_key_starts_but_ask_is_500(make_client):
    c = make_client(configured=False)
    assert c.get("/health").json() == {"status": "ok"}
    r = c.post("/ask", json={"question": PATERNITY})
    assert_error(r, 500)
    assert r.json() == {"error": "LLM provider not configured: set GROQ_API_KEY"}


def test_unknown_route_and_method_use_error_body(client):
    assert_error(client.get("/nope"), 404)
    assert_error(client.get("/ask"), 405)


def test_debug_endpoint_has_extras_but_ask_does_not(client):
    d = client.post("/ask/debug", json={"question": PATERNITY}).json()
    assert {"retrieval", "gate", "evidence_ids_raw", "dropped_ids", "latency_ms", "model"} <= set(d)
    assert set(client.post("/ask", json={"question": PATERNITY}).json()) == CONTRACT_KEYS
