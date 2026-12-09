"""Shared fixtures. No network and no API key: the LLM is always a FakeLLM.

The real fastembed model is used by default (downloaded once into .fastembed_cache/).
Set EMBEDDER=hashing to use a download-free fake embedder instead.
"""

from __future__ import annotations

import os

import pytest

from app.config import Settings
from app.index import HybridIndex, make_embedder
from app.ingest import load_corpus
from app.llm import FakeLLM
from app.pipeline import Pipeline


def make_settings(**overrides) -> Settings:
    base = {
        "groq_api_key": None,
        "embedder": os.environ.get("EMBEDDER", "fastembed"),
        "llm_timeout_s": 5,
        "request_budget_s": 20,
    }
    base.update(overrides)
    return Settings(_env_file=None, **base)


@pytest.fixture(scope="session")
def settings() -> Settings:
    return make_settings()


@pytest.fixture(scope="session")
def corpus(settings):
    return load_corpus(settings.policies_path)


@pytest.fixture(scope="session")
def index(settings, corpus):
    return HybridIndex(corpus, make_embedder(settings))


@pytest.fixture
def make_pipeline(settings, corpus, index):
    def _make(llm=None, **overrides) -> Pipeline:
        s = settings.model_copy(update=overrides) if overrides else settings
        return Pipeline(s, corpus, index, llm if llm is not None else FakeLLM())

    return _make


@pytest.fixture
def make_client(settings, corpus, index):
    """TestClient around a fresh app with an injected pipeline (lifespan runs on enter)."""
    from fastapi.testclient import TestClient

    from app.main import create_app

    clients = []

    def _make(llm=None, configured: bool = True, **overrides) -> TestClient:
        s = settings.model_copy(update=overrides) if overrides else settings
        fake = llm if llm is not None else FakeLLM()
        pipeline = Pipeline(s, corpus, index, fake if configured else None)
        client = TestClient(create_app(pipeline), raise_server_exceptions=False)
        client.__enter__()
        client.fake_llm = fake
        clients.append(client)
        return client

    yield _make
    for c in clients:
        c.__exit__(None, None, None)
