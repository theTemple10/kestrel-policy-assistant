"""LLM clients. The pipeline depends only on the LLMClient protocol, so tests inject FakeLLM."""

from __future__ import annotations

import json
import logging
from collections.abc import Callable
from typing import Protocol

log = logging.getLogger(__name__)


# --------------------------------------------------------------------------- errors
class LLMError(Exception):
    """Any provider failure. `public_message` is safe to return in a 500 body."""

    public_message = "LLM provider error"

    def __init__(self, detail: str = "") -> None:
        super().__init__(detail or self.public_message)


class LLMNotConfigured(LLMError):
    def __init__(self, key_var: str | None) -> None:
        self.public_message = (
            f"LLM provider not configured: set {key_var}" if key_var else "LLM provider not configured"
        )
        super().__init__(self.public_message)


class LLMUnavailable(LLMError):
    public_message = "LLM provider unavailable"


class LLMRateLimited(LLMError):
    public_message = "LLM provider rate-limited, try again"

    def __init__(self, detail: str = "", retry_after: float | None = None) -> None:
        super().__init__(detail)
        self.retry_after = retry_after


class LLMBadOutput(LLMError):
    public_message = "LLM returned an invalid response"


# --------------------------------------------------------------------------- protocol
class LLMClient(Protocol):
    model: str

    def complete(self, messages: list[dict], timeout: float) -> str:
        """Return the raw text of one chat completion (expected to be a JSON object)."""
        ...


def _retry_after_seconds(headers) -> float | None:
    if not headers:
        return None
    for name in ("retry-after", "x-ratelimit-reset-requests", "x-ratelimit-reset-tokens"):
        value = headers.get(name)
        if not value:
            continue
        value = str(value).strip()
        try:
            return float(value.rstrip("s")) if value.endswith("s") and "m" not in value else float(value)
        except ValueError:
            continue
    return None


class OpenAICompatibleClient:
    """Groq / OpenAI / Ollama through the OpenAI SDK (base_url selects the provider)."""

    def __init__(
        self,
        *,
        api_key: str,
        model: str,
        base_url: str | None,
        max_tokens: int = 2000,
        reasoning_effort: str | None = None,
    ) -> None:
        import openai

        self._openai = openai
        # max_retries=0: retries are handled by the pipeline, inside the request time budget.
        self._client = openai.OpenAI(api_key=api_key, base_url=base_url, max_retries=0)
        self.model = model
        self.max_tokens = max_tokens
        self.reasoning_effort = reasoning_effort

    def complete(self, messages: list[dict], timeout: float) -> str:
        oa = self._openai
        extra = {"reasoning_effort": self.reasoning_effort} if self.reasoning_effort else {}
        try:
            resp = self._client.chat.completions.create(
                model=self.model,
                messages=messages,
                temperature=0,
                max_tokens=self.max_tokens,
                response_format={"type": "json_object"},
                timeout=timeout,
                **extra,
            )
        except oa.RateLimitError as e:
            raise LLMRateLimited(str(e), retry_after=_retry_after_seconds(e.response.headers)) from e
        except (oa.APITimeoutError, oa.APIConnectionError) as e:
            raise LLMUnavailable(f"{type(e).__name__}: {e}") from e
        except oa.APIStatusError as e:
            if e.status_code >= 500:
                raise LLMUnavailable(f"provider HTTP {e.status_code}") from e
            if e.status_code in (401, 403):
                raise LLMError(f"provider rejected credentials (HTTP {e.status_code})") from e
            # 400 json_validate_failed etc.: treat as bad output so the pipeline retries once.
            raise LLMBadOutput(f"provider HTTP {e.status_code}: {e.message}") from e
        except oa.OpenAIError as e:
            raise LLMError(f"{type(e).__name__}: {e}") from e
        choice = resp.choices[0]
        if choice.finish_reason == "length":
            raise LLMBadOutput("completion truncated (finish_reason=length)")
        return choice.message.content or ""


class FakeLLM:
    """Deterministic stand-in for tests.

    `responder(question, context_ids, call_index) -> dict | str | Exception` decides each reply;
    by default it cites the first evidence ID in the context.
    """

    model = "fake-llm"

    def __init__(self, responder: Callable[[str, list[str], int], object] | None = None) -> None:
        self.responder = responder or self._default
        self.calls: list[list[dict]] = []

    @property
    def call_count(self) -> int:
        return len(self.calls)

    @staticmethod
    def _default(question: str, context_ids: list[str], call_index: int) -> object:
        return {"answerable": True, "answer": "Fake answer.", "evidence_ids": context_ids[:1]}

    def complete(self, messages: list[dict], timeout: float) -> str:
        import re

        self.calls.append(messages)
        first_user = next(m["content"] for m in messages if m["role"] == "user")
        question = first_user.rsplit("Question:", 1)[-1].strip()
        context_ids = re.findall(r"^\[(\d{2}-\d+-\d+)\]", first_user, flags=re.MULTILINE)
        out = self.responder(question, context_ids, self.call_count - 1)
        if isinstance(out, Exception):
            raise out
        return out if isinstance(out, str) else json.dumps(out)
