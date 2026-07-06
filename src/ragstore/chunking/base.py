"""Chunking abstraction: a pluggable ``ChunkingMethod`` with a small registry.

A collection picks a strategy via its config (``chunk_strategy``); the deployment sets
the default. Each strategy owns its parameters (read from the collection config) and
validates them at construction — fail loud on an unknown strategy or bad params.

``fits()`` lets a strategy declare whether it suits a given document, which enables
per-document selection (e.g. ContextualHeadings only fits short, lightly-structured docs).
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any


@dataclass
class Chunk:
    """A chunk: the exact text to embed + store, plus per-chunk metadata."""

    text: str
    metadata: dict[str, Any] = field(default_factory=dict)


class ChunkingMethod(ABC):
    #: registry key, set on each subclass
    name: str

    @classmethod
    @abstractmethod
    def from_config(cls, config: dict[str, Any]) -> ChunkingMethod:
        """Build the method from a collection config, validating params (fail loud)."""

    @abstractmethod
    def chunk(self, text: str, doc_metadata: dict[str, Any]) -> list[Chunk]:
        """Split a document into chunks (text ready to embed + store)."""

    def fits(self, text: str, doc_metadata: dict[str, Any]) -> bool:
        """Whether this method is a good fit for this document (for per-doc selection)."""
        return True


_REGISTRY: dict[str, type[ChunkingMethod]] = {}


def register(cls: type[ChunkingMethod]) -> type[ChunkingMethod]:
    _REGISTRY[cls.name] = cls
    return cls


def available() -> list[str]:
    return sorted(_REGISTRY)


def get_chunker(config: dict[str, Any]) -> ChunkingMethod:
    """Resolve + build the chunking method named by ``config['chunk_strategy']``."""
    name = config.get("chunk_strategy", "sliding_window")
    cls = _REGISTRY.get(name)
    if cls is None:
        raise ValueError(f"unknown chunk_strategy {name!r}; available: {available()}")
    return cls.from_config(config)


# Reserved doc-metadata keys carrying an explicit per-document strategy override
# (highest precedence). Recorded on the document so it survives reindex.
DOC_STRATEGY_KEY = "_chunk_strategy"
DOC_PARAMS_KEY = "_chunk_params"

# Deterministic priority for ``chunk_strategy: "auto"`` — most structure-aware first,
# ending with a strategy whose ``fits()`` is unconditionally True (the fallback).
AUTO_STRATEGY = "auto"
AUTO_PRIORITY = ("contextual_headings", "markdown_structure", "sliding_window")


def validate_chunk_config(config: dict[str, Any]) -> None:
    """Validate a collection's chunking config at create time (fail loud).

    Accepts the literal ``"auto"`` (validates every candidate builds) in addition to a
    concrete registered strategy.
    """
    if config.get("chunk_strategy") == AUTO_STRATEGY:
        for name in AUTO_PRIORITY:
            get_chunker({**config, "chunk_strategy": name})
        return
    get_chunker(config)


def select_chunker(
    collection_config: dict[str, Any],
    doc_metadata: dict[str, Any],
    text: str,
) -> tuple[ChunkingMethod, str]:
    """Resolve the chunking method for a single document.

    Precedence: explicit per-document override (``_chunk_strategy`` in ``doc_metadata``)
    > collection ``chunk_strategy`` (which may be the literal ``"auto"``) > deployment
    default. Returns the built method and its strategy name (for observability + reindex
    correctness). Fails loud on an unknown/invalid override.
    """
    override = doc_metadata.get(DOC_STRATEGY_KEY)
    if override is not None:
        if override == AUTO_STRATEGY:
            raise ValueError(
                "per-document chunk_strategy override must be a concrete strategy, not 'auto'"
            )
        params = doc_metadata.get(DOC_PARAMS_KEY) or {}
        if not isinstance(params, dict):
            raise ValueError(f"{DOC_PARAMS_KEY} must be an object, got {type(params).__name__}")
        merged = {**collection_config, **params, "chunk_strategy": override}
        return get_chunker(merged), override

    if collection_config.get("chunk_strategy") == AUTO_STRATEGY:
        for name in AUTO_PRIORITY:
            candidate = get_chunker({**collection_config, "chunk_strategy": name})
            if candidate.fits(text, doc_metadata):
                return candidate, name
        # AUTO_PRIORITY ends with sliding_window (fits() == True), so this is unreachable.
        raise ValueError("no chunking strategy fit the document")  # pragma: no cover

    name = collection_config.get("chunk_strategy", "sliding_window")
    return get_chunker(collection_config), name


def _int_param(config: dict[str, Any], key: str, default: int, minimum: int = 1) -> int:
    value = config.get(key, default)
    if not isinstance(value, int) or isinstance(value, bool) or value < minimum:
        raise ValueError(f"{key} must be an int >= {minimum}, got {value!r}")
    return value
