"""Browser UI (not part of the contract): the page is served and the policy text it shows
contains every quote the API can cite, so the page can always highlight a citation."""

from __future__ import annotations

import pytest


@pytest.fixture
def client(make_client):
    return make_client()


def test_root_serves_the_page(client):
    r = client.get("/")
    assert r.status_code == 200
    assert r.headers["content-type"].startswith("text/html")
    assert "Kestrel Nova Policy Q&amp;A" in r.text
    assert "/ask/debug" in r.text and "/ui/policies" in r.text


def test_policies_lists_every_document_and_section(client, corpus):
    r = client.get("/ui/policies")
    assert r.status_code == 200
    docs = r.json()["documents"]
    assert [d["doc_id"] for d in docs] == sorted(corpus.documents)
    assert sum(len(d["sections"]) for d in docs) == len(corpus.sections)
    for d in docs:
        assert set(d) == {"doc_id", "title", "policy_code", "sections"}
        for s in d["sections"]:
            assert set(s) == {"number", "title", "body"}


def test_every_citable_quote_appears_in_the_section_the_page_shows(client, corpus):
    bodies = {
        (d["doc_id"], s["number"]): s["body"]
        for d in client.get("/ui/policies").json()["documents"]
        for s in d["sections"]
    }
    for unit in corpus.units.values():
        assert unit.text in bodies[(unit.doc_id, unit.section)], unit.id


def test_ui_routes_stay_out_of_the_openapi_schema(client):
    paths = client.get("/openapi.json").json()["paths"]
    assert "/" not in paths and "/ui/policies" not in paths
    assert {"/health", "/ask"} <= set(paths)
