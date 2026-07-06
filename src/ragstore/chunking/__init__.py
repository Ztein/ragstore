"""Pluggable chunking strategies.

Importing this package registers the built-in strategies. Use ``get_chunker(config)``
to build the one named by a collection's ``chunk_strategy`` config.
"""

from __future__ import annotations

from ragstore.chunking.base import (
    DOC_PARAMS_KEY,
    DOC_STRATEGY_KEY,
    Chunk,
    ChunkingMethod,
    available,
    get_chunker,
    register,
    select_chunker,
    validate_chunk_config,
)

# Register built-ins (import for side effect).
from ragstore.chunking.contextual_headings import ContextualHeadings
from ragstore.chunking.markdown_structure import MarkdownStructure
from ragstore.chunking.sliding_window import SlidingWindow

__all__ = [
    "DOC_PARAMS_KEY",
    "DOC_STRATEGY_KEY",
    "Chunk",
    "ChunkingMethod",
    "ContextualHeadings",
    "MarkdownStructure",
    "SlidingWindow",
    "available",
    "get_chunker",
    "register",
    "select_chunker",
    "validate_chunk_config",
]
