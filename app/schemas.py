"""Request/response models for the public API (see docs/API_CONTRACT.md)."""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, ConfigDict, Field, StrictStr, field_validator

MAX_QUESTION_CHARS = 1000
REFUSAL_ANSWER = "The policy documents do not contain information about this."


class AskRequest(BaseModel):
    model_config = ConfigDict(extra="ignore")

    # StrictStr: 123 / true / null are rejected instead of coerced.
    question: StrictStr

    @field_validator("question")
    @classmethod
    def _check_question(cls, v: str) -> str:
        if not v.strip():
            raise ValueError("question must not be empty or whitespace-only")
        if len(v) > MAX_QUESTION_CHARS:
            raise ValueError(f"question must be at most {MAX_QUESTION_CHARS} characters")
        # Returned unchanged: the response echoes the question exactly as received.
        return v


class Citation(BaseModel):
    doc_id: str
    section: str
    quote: str


class AskResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    question: str
    answered: bool
    answer: str
    citations: list[Citation]


class HealthResponse(BaseModel):
    status: str = "ok"


class ErrorResponse(BaseModel):
    error: str


class DebugAskResponse(AskResponse):
    """Non-contract debug response: the normal fields plus pipeline internals."""

    model_config = ConfigDict(extra="forbid")

    retrieval: list[dict[str, Any]] = Field(default_factory=list)
    gate: dict[str, Any] = Field(default_factory=dict)
    evidence_ids_raw: list[str] = Field(default_factory=list)
    dropped_ids: list[str] = Field(default_factory=list)
    latency_ms: int = 0
    model: str = ""
