"""Chunking strategies — pure unit tests (no network)."""

import pytest

from ragstore.chunking import (
    ContextualHeadings,
    MarkdownStructure,
    SlidingWindow,
    available,
    get_chunker,
)
from ragstore.chunking.base import Chunk

MD = "# Title\nintro\n## A\nalpha text\n## B\nbeta text\n"


def test_registry_has_the_three():
    assert {"sliding_window", "markdown_structure", "contextual_headings"} <= set(available())


def test_get_chunker_default_is_sliding_window():
    assert isinstance(get_chunker({}), SlidingWindow)


def test_get_chunker_unknown_fails_loud():
    with pytest.raises(ValueError, match="unknown chunk_strategy"):
        get_chunker({"chunk_strategy": "nope"})


def test_bad_params_fail_loud():
    with pytest.raises(ValueError):
        get_chunker({"chunk_strategy": "sliding_window", "chunk_size": 0})


def test_sliding_window_chunks():
    c = get_chunker({"chunk_strategy": "sliding_window", "chunk_size": 5, "chunk_overlap": 1})
    chunks = c.chunk("one two three four five six seven eight nine ten", {})
    assert chunks and all(isinstance(x, Chunk) for x in chunks)
    assert len(chunks) >= 2
    assert c.fits("anything", {}) is True


def test_markdown_structure_splits_with_heading_paths():
    c = get_chunker({"chunk_strategy": "markdown_structure"})
    assert isinstance(c, MarkdownStructure)
    chunks = c.chunk(MD, {})
    paths = {tuple(x.metadata["heading_path"]) for x in chunks}
    assert ("Title", "A") in paths and ("Title", "B") in paths
    assert c.fits(MD, {}) is True
    assert c.fits("no headings at all here", {}) is False


def test_contextual_headings_prepends_context():
    c = get_chunker({"chunk_strategy": "contextual_headings"})
    assert isinstance(c, ContextualHeadings)
    chunks = c.chunk(MD, {"title": "Handbook", "path": "/docs/h.md"})
    a = next(x for x in chunks if x.metadata["heading_path"] == ["Title", "A"])
    assert "Document: Handbook" in a.text
    assert "Path: /docs/h.md" in a.text
    assert "Section: Title" in a.text  # ancestor heading trail
    assert "alpha text" in a.text


def test_contextual_headings_fit_guard_on_many_headings():
    c = get_chunker({"chunk_strategy": "contextual_headings", "heading_max": 3})
    many = "\n".join(f"# H{i}\nbody{i}" for i in range(10))
    assert c.fits(many, {}) is False
    assert c.fits(MD, {}) is True
