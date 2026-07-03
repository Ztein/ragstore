"""SlidingWindow — the robust, structure-agnostic baseline.

Word window with overlap and a hard character cap (reuses ``chunker.chunk_text``).
Always applicable; the fallback when a document has no usable structure.
"""

from __future__ import annotations

from typing import Any

from ragstore.chunker import DEFAULT_MAX_CHUNK_CHARS, chunk_text
from ragstore.chunking.base import Chunk, ChunkingMethod, _int_param, register


@register
class SlidingWindow(ChunkingMethod):
    name = "sliding_window"

    def __init__(self, chunk_size: int, chunk_overlap: int, max_chunk_chars: int) -> None:
        if chunk_overlap >= chunk_size:
            raise ValueError("chunk_overlap must be < chunk_size")
        self.chunk_size = chunk_size
        self.chunk_overlap = chunk_overlap
        self.max_chunk_chars = max_chunk_chars

    @classmethod
    def from_config(cls, config: dict[str, Any]) -> SlidingWindow:
        return cls(
            chunk_size=_int_param(config, "chunk_size", 200),
            chunk_overlap=_int_param(config, "chunk_overlap", 40, minimum=0),
            max_chunk_chars=_int_param(config, "max_chunk_chars", DEFAULT_MAX_CHUNK_CHARS),
        )

    def chunk(self, text: str, doc_metadata: dict[str, Any]) -> list[Chunk]:
        texts = chunk_text(text, self.chunk_size, self.chunk_overlap, self.max_chunk_chars)
        return [Chunk(text=t) for t in texts]
