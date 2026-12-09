"""Application settings, read only from environment variables (and an optional .env file)."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

ROOT_DIR = Path(__file__).resolve().parent.parent

PROVIDER_BASE_URLS: dict[str, str | None] = {
    "groq": "https://api.groq.com/openai/v1",
    "openai": None,  # SDK default
    "ollama": "http://localhost:11434/v1",
}

# Calibrated from eval/reports/retrieval_report.md (see README, "How refusal works").
DEFAULT_MIN_DENSE_SCORE = 0.58


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=ROOT_DIR / ".env",
        env_file_encoding="utf-8-sig",  # tolerate a BOM (older Notepad)
        extra="ignore",
        case_sensitive=False,
    )

    port: int = 8000
    host: str = "0.0.0.0"
    log_level: str = "INFO"

    llm_provider: str = "groq"
    # llama-3.3-70b-versatile was retired on Groq (checked via GET /models on 2026-12-09).
    llm_model: str = "openai/gpt-oss-120b"
    llm_base_url: str | None = None
    groq_api_key: str | None = None
    openai_api_key: str | None = None
    llm_timeout_s: float = 20.0
    # Reasoning models (gpt-oss) spend completion tokens on reasoning, so leave headroom.
    llm_max_tokens: int = 2000
    llm_reasoning_effort: str | None = None  # low|medium|high; sent only when set
    request_budget_s: float = 50.0

    embed_model: str = "BAAI/bge-small-en-v1.5"
    embed_cache_dir: str = ".fastembed_cache"
    embedder: str = "fastembed"  # "hashing" = download-free fake, for tests only
    top_k: int = 8
    min_dense_score: float = DEFAULT_MIN_DENSE_SCORE
    policies_dir: str = "policies"

    @field_validator("llm_base_url", "groq_api_key", "openai_api_key", "llm_reasoning_effort", mode="before")
    @classmethod
    def _blank_to_none(cls, v: object) -> object:
        if isinstance(v, str) and not v.strip():
            return None
        return v

    @field_validator("llm_provider", mode="before")
    @classmethod
    def _lower_provider(cls, v: object) -> object:
        return v.strip().lower() if isinstance(v, str) else v

    # ---- derived values -------------------------------------------------
    def _resolve(self, p: str) -> Path:
        path = Path(p)
        return path if path.is_absolute() else ROOT_DIR / path

    @property
    def policies_path(self) -> Path:
        return self._resolve(self.policies_dir)

    @property
    def embed_cache_path(self) -> Path:
        return self._resolve(self.embed_cache_dir)

    @property
    def resolved_base_url(self) -> str | None:
        if self.llm_base_url:
            return self.llm_base_url
        return PROVIDER_BASE_URLS.get(self.llm_provider)

    @property
    def api_key_var(self) -> str | None:
        return {"groq": "GROQ_API_KEY", "openai": "OPENAI_API_KEY"}.get(self.llm_provider)

    @property
    def resolved_api_key(self) -> str | None:
        if self.llm_provider == "groq":
            return self.groq_api_key
        if self.llm_provider == "openai":
            return self.openai_api_key
        if self.llm_provider == "ollama":
            return "ollama"  # Ollama ignores the key, but the SDK requires one
        return None

    @property
    def key_placeholder(self) -> bool:
        key = self.resolved_api_key or ""
        return key.startswith("your_") and key.endswith("_here")


@lru_cache
def get_settings() -> Settings:
    return Settings()
