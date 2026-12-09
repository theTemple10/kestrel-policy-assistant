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
