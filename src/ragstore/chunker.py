"""Word-based chunking with configurable size, overlap, and a hard char cap.

Mirrors doclib's simple, predictable chunker. Returns chunks in order; each chunk is
``chunk_size`` words with ``chunk_overlap`` words shared with the previous chunk.

Word counts underestimate tokens for URL/link-dense text (a markdown link is one
"word" but 30-50 tokens), which used to produce chunks beyond the embedding
model's 512-token window. ``max_chunk_chars`` (default 900 — observed worst case is ~2.2 chars/token
for dense German financial text, so 900 chars ≈ 410 tokens) is therefore enforced as a hard cap: oversized
word-chunks are split at the cap, as are single overlong "words".
"""

from __future__ import annotations

DEFAULT_MAX_CHUNK_CHARS = 900


def _hard_split(text: str, max_chars: int) -> list[str]:
    return [text[i : i + max_chars] for i in range(0, len(text), max_chars)]


def chunk_text(
    text: str,
    chunk_size: int = 200,
    chunk_overlap: int = 40,
    max_chunk_chars: int = DEFAULT_MAX_CHUNK_CHARS,
) -> list[str]:
    if chunk_size <= 0:
        raise ValueError("chunk_size must be positive")
    if chunk_overlap < 0 or chunk_overlap >= chunk_size:
        raise ValueError("chunk_overlap must be >= 0 and < chunk_size")
    if max_chunk_chars <= 0:
        raise ValueError("max_chunk_chars must be positive")

    words = text.split()
    if not words:
        return []

    step = chunk_size - chunk_overlap
    chunks: list[str] = []
    for start in range(0, len(words), step):
        chunk = " ".join(words[start : start + chunk_size])
        if len(chunk) <= max_chunk_chars:
            chunks.append(chunk)
        else:
            chunks.extend(_hard_split(chunk, max_chunk_chars))
        if start + chunk_size >= len(words):
            break
    return chunks
