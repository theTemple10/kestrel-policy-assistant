"""ask(): retrieve → gate → generate → validate evidence → build verified citations → respond.

Refusal has three layers and fails closed:
  1. retrieval gate: best dense cosine < MIN_DENSE_SCORE → refuse without calling the LLM;
  2. LLM judgement: the model returns answerable=false when the excerpts don't contain the answer;
  3. grounding validation: answerable=true but no valid evidence ID (after one corrective
     retry) → refuse. An uncited answer is never returned.
Any provider failure raises LLMError, which the API turns into a 500 (never 200 + refusal).
"""

from __future__ import annotations

import hashlib
import json
import logging
import re
import time
import uuid
from dataclasses import dataclass, field
from typing import Any

from pydantic import BaseModel, ValidationError, field_validator, model_validator

from app.citations import build_citations
from app.config import Settings
from app.index import HybridIndex
from app.ingest import Corpus
from app.llm import (
    LLMBadOutput,
    LLMClient,
    LLMNotConfigured,
    LLMRateLimited,
    LLMUnavailable,
)
from app.prompts import (
    INVALID_JSON_MESSAGE,
    NO_VALID_EVIDENCE_MESSAGE,
    build_messages,
    format_context,
)
from app.schemas import REFUSAL_ANSWER, AskResponse, Citation

log = logging.getLogger("app.pipeline")

_ID_IN_TEXT_RE = re.compile(r"\s*\[\d{2}-\d+-\d+\]")
# Typographic characters some models emit (non-breaking hyphens, narrow no-break spaces).
_ANSWER_CHAR_MAP = str.maketrans({"\u2010": "-", "\u2011": "-", "\u2012": "-", "\u2013": "-",
                                  "\u00a0": " ", "\u202f": " ", "\u2009": " ", "\u2007": " "})


def clean_answer(text: str) -> str:
    """Plain-text answer: drop stray evidence IDs, normalise odd hyphens/spaces."""
    text = _ID_IN_TEXT_RE.sub("", text).translate(_ANSWER_CHAR_MAP)
    return re.sub(r"[ \t]{2,}", " ", text).strip()
MIN_CALL_TIMEOUT_S = 2.0


class LLMOutput(BaseModel):
    answerable: bool
    answer: str = ""
    evidence_ids: list[str] = []

    @field_validator("evidence_ids", mode="before")
    @classmethod
    def _ids_as_strings(cls, v: Any) -> Any:
        if isinstance(v, list):
            return [str(x) for x in v]
        return v

    @model_validator(mode="after")
    def _answer_present(self) -> "LLMOutput":
        if self.answerable and not self.answer.strip():
            raise ValueError("answerable=true requires a non-empty answer")
        return self


def parse_llm_output(raw: str) -> LLMOutput:
    text = raw.strip()
    if text.startswith("```"):  # tolerate fenced JSON from looser providers
        text = text.strip("`")
        text = text[text.find("{") :]
    try:
        data = json.loads(text)
    except json.JSONDecodeError as e:
        raise LLMBadOutput(f"invalid JSON: {e}") from e
    if not isinstance(data, dict):
        raise LLMBadOutput("JSON is not an object")
    try:
        return LLMOutput.model_validate(data)
    except ValidationError as e:
        raise LLMBadOutput(f"schema mismatch: {e.errors()[:2]}") from e


@dataclass
class AskResult:
    response: AskResponse
    retrieval: list[dict] = field(default_factory=list)
    gate: dict = field(default_factory=dict)
    evidence_ids_raw: list[str] = field(default_factory=list)
    dropped_ids: list[str] = field(default_factory=list)
    latency_ms: int = 0
    model: str = ""
    llm_calls: int = 0


class _Budget:
    def __init__(self, total_s: float) -> None:
        self.start = time.monotonic()
        self.total = total_s

    @property
    def elapsed(self) -> float:
        return time.monotonic() - self.start

    @property
    def remaining(self) -> float:
        return self.total - self.elapsed


class Pipeline:
    def __init__(
        self,
        settings: Settings,
        corpus: Corpus,
        index: HybridIndex,
        llm: LLMClient | None,
    ) -> None:
        self.settings = settings
        self.corpus = corpus
        self.index = index
        self.llm = llm

    # ------------------------------------------------------------------ helpers
    def _refusal(self, question: str) -> AskResponse:
        return AskResponse(question=question, answered=False, answer=REFUSAL_ANSWER, citations=[])

    def _call(self, messages: list[dict], budget: _Budget, result: AskResult) -> str:
        """One LLM call within the remaining budget; one rate-limit retry if it fits."""
        assert self.llm is not None
        for attempt in (1, 2):
            timeout = min(self.settings.llm_timeout_s, budget.remaining - 1.0)
            if timeout < MIN_CALL_TIMEOUT_S:
                raise LLMUnavailable("request time budget exhausted")
            result.llm_calls += 1
            try:
                return self.llm.complete(messages, timeout=timeout)
            except LLMRateLimited as e:
                wait = e.retry_after
                fits = wait is not None and wait + MIN_CALL_TIMEOUT_S + 1.0 < budget.remaining
                if attempt == 1 and fits:
                    log.warning("Rate-limited; retrying after %.1fs", wait)
                    time.sleep(wait)
                    continue
                raise
        raise LLMUnavailable("unreachable")  # pragma: no cover

    def _generate(self, messages: list[dict], budget: _Budget, result: AskResult) -> LLMOutput:
        """Call + parse, retrying once on invalid JSON / schema."""
        raw = self._call(messages, budget, result)
        try:
            return parse_llm_output(raw)
        except LLMBadOutput as e:
            log.warning("LLM output invalid (%s); retrying once", e)
            retry = messages + [
                {"role": "assistant", "content": raw},
                {"role": "user", "content": INVALID_JSON_MESSAGE},
            ]
            return parse_llm_output(self._call(retry, budget, result))

    def _validate_ids(
        self, ids: list[str], allowed: set[str]
    ) -> tuple[list[Citation], list[str]]:
        cleaned = [i.strip().strip("[]").strip() for i in ids]
        in_context = [i for i in cleaned if i in allowed]
        dropped = [i for i in cleaned if i not in allowed]
        citations, failed = build_citations(in_context, self.corpus)
        return citations, dropped + failed

    # ------------------------------------------------------------------ main
    def ask(self, question: str) -> AskResult:
        budget = _Budget(self.settings.request_budget_s)
        request_id = uuid.uuid4().hex[:12]
        result = AskResult(response=self._refusal(question), model=getattr(self.llm, "model", ""))

        if self.llm is None:
            raise LLMNotConfigured(self.settings.api_key_var)

        search = self.index.search(question, k=self.settings.top_k)
        result.retrieval = [h.as_dict() for h in search.hits]
        passed = search.max_dense >= self.settings.min_dense_score
        result.gate = {
            "passed": passed,
            "max_dense": round(search.max_dense, 4),
            "threshold": self.settings.min_dense_score,
        }

        if passed:
            context = format_context(search.hits, self.corpus)
            allowed = {u.id for h in search.hits for u in h.section.units}
            messages = build_messages(context, question)

            out = self._generate(messages, budget, result)
            result.evidence_ids_raw = list(out.evidence_ids)
            citations: list[Citation] = []
            if out.answerable:
                citations, dropped = self._validate_ids(out.evidence_ids, allowed)
                result.dropped_ids.extend(dropped)
                if not citations:
                    log.warning("answerable=true without valid evidence; corrective retry")
                    retry = messages + [
                        {"role": "assistant", "content": out.model_dump_json()},
                        {"role": "user", "content": NO_VALID_EVIDENCE_MESSAGE},
                    ]
                    out = self._generate(retry, budget, result)
                    result.evidence_ids_raw.extend(out.evidence_ids)
                    if out.answerable:
                        citations, dropped = self._validate_ids(out.evidence_ids, allowed)
                        result.dropped_ids.extend(dropped)

            if out.answerable and citations:
                answer = clean_answer(out.answer)
                result.response = AskResponse(
                    question=question, answered=True, answer=answer, citations=citations
                )
            # else: stays a refusal (layer 2 or layer 3)

        result.latency_ms = int(budget.elapsed * 1000)
        log.info(
            json.dumps(
                {
                    "event": "ask",
                    "request_id": request_id,
                    "question_sha256": hashlib.sha256(question.encode()).hexdigest()[:16],
                    "retrieved": [(h["section"], h["dense"], h["bm25"], h["rrf"]) for h in result.retrieval],
                    "gate": result.gate,
                    "evidence_ids": result.evidence_ids_raw,
                    "dropped_ids": result.dropped_ids,
                    "answered": result.response.answered,
                    "citations": len(result.response.citations),
                    "llm_calls": result.llm_calls,
                    "latency_ms": result.latency_ms,
                    "model": result.model,
                }
            )
        )
        return result


def build_llm(settings: Settings) -> LLMClient | None:
    """Return a configured client, or None (with a warning) if the provider's key is missing."""
    from app.llm import OpenAICompatibleClient

    key = settings.resolved_api_key
    if not key or settings.key_placeholder:
        log.warning(
            "LLM provider %r is not configured (%s missing). The service will start and "
            "/health will work, but /ask will return 500 until it is set.",
            settings.llm_provider,
            settings.api_key_var or "API key",
        )
        return None
    return OpenAICompatibleClient(
        api_key=key,
        model=settings.llm_model,
        base_url=settings.resolved_base_url,
        max_tokens=settings.llm_max_tokens,
        reasoning_effort=settings.llm_reasoning_effort,
    )
