"""Application configuration.

Fail-loud principle: required settings have no defaults, so a missing value raises
at load time with a clear message. Provider settings for *generation* (LLM) are
optional at startup and enforced only when a request actually uses ``generate``
(see :func:`require_llm`).
"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Any

from pydantic import ValidationError, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

# Secrets that may be supplied indirectly via a `<NAME>_FILE` env var pointing at a
# file (the Docker/Kubernetes secret-file pattern; same convention as figmark). Each
# has a matching `<name>_file` field below. Non-secret config is never file-indirected.
_SECRET_FIELDS = (
    "ragstore_api_key",
    "embedding_api_key",
    "llm_api_key",
    "weaviate_api_key",
)


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    # Inbound auth (Bearer) — required.
    ragstore_api_key: str
    ragstore_api_key_file: str | None = None

    # SQLite (relational source of truth + job queue) — required.
    sqlite_path: str

    # Weaviate (vectors + hybrid search) — required host/port, secure off by default.
    weaviate_http_host: str = "localhost"
    weaviate_http_port: int = 8080
    weaviate_http_secure: bool = False
    weaviate_grpc_host: str = "localhost"
    weaviate_grpc_port: int = 50051
    weaviate_grpc_secure: bool = False
    weaviate_api_key: str | None = None
    weaviate_api_key_file: str | None = None
    # Bounded startup readiness wait: retry the initial Weaviate connect for up to
    # WEAVIATE_STARTUP_TIMEOUT seconds (WEAVIATE_STARTUP_BACKOFF between attempts) so a
    # cold boot where Weaviate comes up a few seconds later doesn't crash-loop ragstore.
    # After the timeout it still fails loud (a gate, not a fallback). 0 = single attempt.
    weaviate_startup_timeout: float = 60.0
    weaviate_startup_backoff: float = 2.0

    # Embeddings — component-owned, external provider. All required.
    embedding_base_url: str
    embedding_model: str
    embedding_api_key: str
    embedding_api_key_file: str | None = None
    embedding_dim: int
    # Asymmetric encoding: prefixes applied to the query vs. passages before embedding.
    # Default empty = symmetric (e.g. OpenAI). For e5: "query: " / "passage: ". For
    # instruction models (e5-instruct, NV-Embed/nemotron): put the full query instruction
    # in embedding_query_prefix and leave embedding_passage_prefix empty.
    embedding_query_prefix: str = ""
    embedding_passage_prefix: str = ""

    # Default chunking strategy for new collections (override per-collection in config).
    chunk_default_strategy: str = "sliding_window"

    # Generation (LLM) — optional at startup, required only when used.
    llm_base_url: str | None = None
    llm_model: str | None = None
    llm_api_key: str | None = None
    llm_api_key_file: str | None = None

    @model_validator(mode="before")
    @classmethod
    def _resolve_secret_files(cls, data: Any) -> Any:
        """Read each secret from its `<NAME>_FILE` when set.

        Fail loud if both the inline value and the file are given (ambiguous), or if the
        file cannot be read. A required secret with neither still triggers the normal
        required-field error downstream.
        """
        if not isinstance(data, dict):
            return data
        # Settings sources key by field name (lowercase); index case-insensitively.
        by_lower = {str(k).lower(): k for k in data}

        def _value(field: str) -> Any:
            key = by_lower.get(field)
            return data[key] if key is not None else None

        for name in _SECRET_FIELDS:
            file_path = _value(f"{name}_file")
            if file_path in (None, ""):
                continue
            if _value(name) not in (None, ""):
                raise ValueError(
                    f"{name.upper()} and {name.upper()}_FILE are both set; provide only one"
                )
            try:
                content = Path(file_path).read_text(encoding="utf-8").strip()
            except OSError as exc:
                raise ValueError(
                    f"{name.upper()}_FILE could not be read: {file_path} ({exc})"
                ) from exc
            if not content:
                raise ValueError(f"{name.upper()}_FILE is empty: {file_path}")
            data[name] = content
        return data


def load_settings(**overrides: object) -> Settings:
    """Load settings, raising a clear RuntimeError if anything required is missing."""
    try:
        return Settings(**overrides)  # type: ignore[arg-type]
    except ValidationError as exc:
        raise RuntimeError(f"Invalid ragstore configuration:\n{exc}") from exc


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return load_settings()


def require_llm(settings: Settings) -> tuple[str, str, str]:
    """Return (base_url, model, api_key) for generation, failing loud if unconfigured."""
    if not settings.llm_base_url or not settings.llm_model or not settings.llm_api_key:
        raise RuntimeError(
            "Generation requested but LLM is not configured: set "
            "LLM_BASE_URL, LLM_MODEL and LLM_API_KEY."
        )
    return settings.llm_base_url, settings.llm_model, settings.llm_api_key
