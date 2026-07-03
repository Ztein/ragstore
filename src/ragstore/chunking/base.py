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


def _int_param(config: dict[str, Any], key: str, default: int, minimum: int = 1) -> int:
    value = config.get(key, default)
    if not isinstance(value, int) or isinstance(value, bool) or value < minimum:
        raise ValueError(f"{key} must be an int >= {minimum}, got {value!r}")
    return value
