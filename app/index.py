"""Hybrid retrieval: dense (fastembed bge-small) + sparse (BM25), fused with Reciprocal Rank Fusion.

One retrieval chunk per policy section. The indexed text is a contextual header
("{title} ({policy_code}) > {n}. {section title}") followed by the section body with Markdown
stripped, so a section like "4. Accommodation" is still found for "hotel on a work trip".
"""

from __future__ import annotations

import hashlib
import logging
import os
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

import numpy as np
from py_rust_stemmers import SnowballStemmer
from rank_bm25 import BM25Okapi

from app.ingest import Corpus, Section, strip_markdown

log = logging.getLogger(__name__)

RRF_K = 60

STOP_WORDS = frozenset(
    """a an the and or of to in on at for from by with is are was were be been being do does did
    i me my we our you your it its this that these those what which who whom how when where why
    can could should would will shall may might must have has had if than then so as about into
    there their they them he she his her any all""".split()
)

_THOUSANDS_RE = re.compile(r"(?<=\d),(?=\d{3}\b)")
_TOKEN_RE = re.compile(r"[a-z0-9]+")
_STEMMER = SnowballStemmer("english")


def tokenize(text: str) -> list[str]:
    """Lowercase, split on non-alphanumerics, keep numbers (80,000 -> 80000), drop stop words,
    then Snowball-stem so "approve" matches "approvals" and "password" matches "Passwords"."""
    text = _THOUSANDS_RE.sub("", text.lower())
    return [_STEMMER.stem_word(t) for t in _TOKEN_RE.findall(text) if t not in STOP_WORDS]


# --------------------------------------------------------------------------- embedders
class Embedder(Protocol):
    name: str

    def embed_passages(self, texts: list[str]) -> np.ndarray: ...

    def embed_query(self, text: str) -> np.ndarray: ...


def _l2_normalise(m: np.ndarray) -> np.ndarray:
    m = np.asarray(m, dtype=np.float32)
    norms = np.linalg.norm(m, axis=-1, keepdims=True)
    norms[norms == 0] = 1.0
    return m / norms


class FastEmbedder:
    """Local ONNX embeddings via fastembed. bge's query instruction is applied by query_embed."""

    def __init__(self, model_name: str, cache_dir: Path) -> None:
        # Quiet, harmless first-download warnings from huggingface_hub (symlinks on Windows,
        # unauthenticated requests). Must be set before fastembed/huggingface_hub is imported.
        for var, value in (
            ("HF_HUB_DISABLE_SYMLINKS_WARNING", "1"),
            ("HF_HUB_VERBOSITY", "error"),
            ("HF_HUB_DISABLE_TELEMETRY", "1"),
        ):
            os.environ.setdefault(var, value)
        from fastembed import TextEmbedding  # imported lazily: heavy

        self.name = model_name
        cache_dir.mkdir(parents=True, exist_ok=True)
        self._model = TextEmbedding(model_name=model_name, cache_dir=str(cache_dir))

    def embed_passages(self, texts: list[str]) -> np.ndarray:
        return _l2_normalise(np.stack(list(self._model.passage_embed(texts))))

    def embed_query(self, text: str) -> np.ndarray:
        return _l2_normalise(np.stack(list(self._model.query_embed(text)))[0])


class HashingEmbedder:
    """Deterministic bag-of-words embedder with no model download (fast tests / CI fallback)."""

    name = "hashing-bow"

    def __init__(self, dim: int = 512) -> None:
        self.dim = dim

    def _vec(self, text: str) -> np.ndarray:
        v = np.zeros(self.dim, dtype=np.float32)
        for tok in tokenize(text):
            h = int.from_bytes(hashlib.md5(tok.encode()).digest()[:4], "little")
            v[h % self.dim] += 1.0
        return v

    def embed_passages(self, texts: list[str]) -> np.ndarray:
        return _l2_normalise(np.stack([self._vec(t) for t in texts]))

    def embed_query(self, text: str) -> np.ndarray:
        return _l2_normalise(self._vec(text))


# --------------------------------------------------------------------------- index
@dataclass
class Hit:
    section: Section
    dense: float
    bm25: float
    rrf: float
    dense_rank: int
    bm25_rank: int | None

    def as_dict(self) -> dict:
        return {
            "section": self.section.key,
            "title": self.section.title,
            "dense": round(self.dense, 4),
            "bm25": round(self.bm25, 4),
            "rrf": round(self.rrf, 5),
            "dense_rank": self.dense_rank,
            "bm25_rank": self.bm25_rank,
        }


@dataclass
class SearchResult:
    hits: list[Hit]
    max_dense: float


class HybridIndex:
    def __init__(self, corpus: Corpus, embedder: Embedder) -> None:
        self.corpus = corpus
        self.embedder = embedder
        self.sections: list[Section] = list(corpus.sections)
        self.chunk_texts = [self.chunk_text(s) for s in self.sections]
        self.matrix = embedder.embed_passages(self.chunk_texts)  # (n, d), L2-normalised
        self.bm25 = BM25Okapi([tokenize(t) for t in self.chunk_texts])
        log.info(
            "Index built: %d sections, embedder=%s, dim=%d",
            len(self.sections), embedder.name, self.matrix.shape[1],
        )

    def chunk_text(self, s: Section) -> str:
        doc = self.corpus.documents[s.doc_id]
        header = f"{doc.title} ({doc.policy_code}) > {s.number}. {s.title}"
        return f"{header}\n{strip_markdown(s.body_raw)}"

    # Individual rankers are public so retrieval_eval.py can ablate them.
    def dense_scores(self, query: str) -> np.ndarray:
        return self.matrix @ self.embedder.embed_query(query)

    def bm25_scores(self, query: str) -> np.ndarray:
        return np.asarray(self.bm25.get_scores(tokenize(query)), dtype=np.float32)

    @staticmethod
    def _ranking(scores: np.ndarray, positive_only: bool = False) -> list[int]:
        order = sorted(range(len(scores)), key=lambda i: (-float(scores[i]), i))
        if positive_only:
            order = [i for i in order if scores[i] > 0]
        return order

    def dense_ranking(self, query: str) -> list[int]:
        return self._ranking(self.dense_scores(query))

    def bm25_ranking(self, query: str) -> list[int]:
        return self._ranking(self.bm25_scores(query), positive_only=True)

    def search(self, query: str, k: int) -> SearchResult:
        dense = self.dense_scores(query)
        sparse = self.bm25_scores(query)
        dense_rank = {i: r for r, i in enumerate(self._ranking(dense), start=1)}
        # BM25 contributes only for sections that share at least one term with the query.
        bm25_rank = {
            i: r for r, i in enumerate(self._ranking(sparse, positive_only=True), start=1)
        }
        fused = []
        for i in range(len(self.sections)):
            score = 1.0 / (RRF_K + dense_rank[i])
            if i in bm25_rank:
                score += 1.0 / (RRF_K + bm25_rank[i])
            fused.append(score)
        order = sorted(range(len(fused)), key=lambda i: (-fused[i], dense_rank[i]))[:k]
        hits = [
            Hit(
                section=self.sections[i],
                dense=float(dense[i]),
                bm25=float(sparse[i]),
                rrf=float(fused[i]),
                dense_rank=dense_rank[i],
                bm25_rank=bm25_rank.get(i),
            )
            for i in order
        ]
        return SearchResult(hits=hits, max_dense=float(dense.max()))


def make_embedder(settings) -> Embedder:
    """EMBEDDER=fastembed (default) or EMBEDDER=hashing (no download; tests/CI only)."""
    if settings.embedder == "hashing":
        return HashingEmbedder()
    return FastEmbedder(settings.embed_model, settings.embed_cache_path)
