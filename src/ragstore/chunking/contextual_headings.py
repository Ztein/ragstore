"""ContextualHeadings — structure-aware chunks that carry "context to the context".

Each chunk is prefixed with the document title, path, and the heading trail (the
ancestor headings on the way to this passage), so a retrieved chunk knows where it sits.
Great for short/medium structured documents; ``fits`` returns False when a document has
too many headings (the prefix stops being useful and eats the embedding budget).
"""

from __future__ import annotations

from typing import Any

from ragstore.chunker import DEFAULT_MAX_CHUNK_CHARS, chunk_text
from ragstore.chunking.base import Chunk, ChunkingMethod, _int_param, register
from ragstore.chunking.markdown_structure import count_headings, split_sections


@register
class ContextualHeadings(ChunkingMethod):
    name = "contextual_headings"

    def __init__(
        self, chunk_size: int, chunk_overlap: int, max_chunk_chars: int, heading_max: int
    ) -> None:
        if chunk_overlap >= chunk_size:
            raise ValueError("chunk_overlap must be < chunk_size")
        self.chunk_size = chunk_size
        self.chunk_overlap = chunk_overlap
        self.max_chunk_chars = max_chunk_chars
        self.heading_max = heading_max

    @classmethod
    def from_config(cls, config: dict[str, Any]) -> ContextualHeadings:
        return cls(
            chunk_size=_int_param(config, "chunk_size", 200),
            chunk_overlap=_int_param(config, "chunk_overlap", 40, minimum=0),
            max_chunk_chars=_int_param(config, "max_chunk_chars", DEFAULT_MAX_CHUNK_CHARS),
            heading_max=_int_param(config, "heading_max", 40),
        )

    def fits(self, text: str, doc_metadata: dict[str, Any]) -> bool:
        n = count_headings(text)
        return 1 <= n <= self.heading_max

    def _context(self, heading_path: list[str], doc_metadata: dict[str, Any]) -> str:
        lines = []
        if doc_metadata.get("title"):
            lines.append(f"Document: {doc_metadata['title']}")
        if doc_metadata.get("path"):
            lines.append(f"Path: {doc_metadata['path']}")
        ancestors = heading_path[:-1]  # own heading is already in the body
        if ancestors:
            lines.append("Section: " + " > ".join(ancestors))
        return ("\n".join(lines) + "\n\n") if lines else ""

    def chunk(self, text: str, doc_metadata: dict[str, Any]) -> list[Chunk]:
        sections = split_sections(text) or [([], text.strip())]
        chunks: list[Chunk] = []
        for heading_path, body in sections:
            context = self._context(heading_path, doc_metadata)
            # Reserve room for the context prefix so context+body fits the char cap.
            body_budget = max(self.max_chunk_chars - len(context), 100)
            for part in chunk_text(body, self.chunk_size, self.chunk_overlap, body_budget):
                chunks.append(Chunk(text=context + part, metadata={"heading_path": heading_path}))
        return chunks
