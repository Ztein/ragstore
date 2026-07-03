"""MarkdownStructure — split on markdown headings into sections.

Each section (a heading and its body) becomes one or more chunks; oversized sections
are sub-split with the sliding window. The heading trail (ancestor headings) is carried
in each chunk's metadata. Good for structured documents; falls back (``fits`` is False)
when the document has no headings.
"""

from __future__ import annotations

import re
from typing import Any

from ragstore.chunker import DEFAULT_MAX_CHUNK_CHARS, chunk_text
from ragstore.chunking.base import Chunk, ChunkingMethod, _int_param, register

_HEADING = re.compile(r"^(#{1,6})\s+(.*\S)\s*$")


def count_headings(text: str) -> int:
    return sum(1 for line in text.splitlines() if _HEADING.match(line))


def split_sections(text: str) -> list[tuple[list[str], str]]:
    """Return [(heading_path, body)] where heading_path ends with the section's own
    heading and body includes the heading line. Preamble before any heading → path []."""
    sections: list[tuple[list[str], str]] = []
    stack: list[tuple[int, str]] = []
    cur_path: list[str] = []
    cur_lines: list[str] = []

    def flush() -> None:
        body = "\n".join(cur_lines).strip()
        if body:
            sections.append((list(cur_path), body))

    for line in text.splitlines():
        m = _HEADING.match(line)
        if m:
            flush()
            level, htext = len(m.group(1)), m.group(2).strip()
            while stack and stack[-1][0] >= level:
                stack.pop()
            stack.append((level, htext))
            cur_path = [h for _, h in stack]
            cur_lines = [line]
        else:
            cur_lines.append(line)
    flush()
    return sections


@register
class MarkdownStructure(ChunkingMethod):
    name = "markdown_structure"

    def __init__(self, chunk_size: int, chunk_overlap: int, max_chunk_chars: int) -> None:
        if chunk_overlap >= chunk_size:
            raise ValueError("chunk_overlap must be < chunk_size")
        self.chunk_size = chunk_size
        self.chunk_overlap = chunk_overlap
        self.max_chunk_chars = max_chunk_chars

    @classmethod
    def from_config(cls, config: dict[str, Any]) -> MarkdownStructure:
        return cls(
            chunk_size=_int_param(config, "chunk_size", 200),
            chunk_overlap=_int_param(config, "chunk_overlap", 40, minimum=0),
            max_chunk_chars=_int_param(config, "max_chunk_chars", DEFAULT_MAX_CHUNK_CHARS),
        )

    def fits(self, text: str, doc_metadata: dict[str, Any]) -> bool:
        return count_headings(text) >= 1

    def chunk(self, text: str, doc_metadata: dict[str, Any]) -> list[Chunk]:
        sections = split_sections(text) or [([], text.strip())]
        chunks: list[Chunk] = []
        for heading_path, body in sections:
            for part in chunk_text(body, self.chunk_size, self.chunk_overlap, self.max_chunk_chars):
                chunks.append(Chunk(text=part, metadata={"heading_path": heading_path}))
        return chunks
