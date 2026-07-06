"""Chunking strategies — pure unit tests (no network)."""

import pytest

from ragstore.chunking import (
    ContextualHeadings,
    MarkdownStructure,
    SlidingWindow,
    available,
    get_chunker,
)
from ragstore.chunking.base import (
    DOC_PARAMS_KEY,
    DOC_STRATEGY_KEY,
    Chunk,
    select_chunker,
    validate_chunk_config,
)

MD = "# Title\nintro\n## A\nalpha text\n## B\nbeta text\n"
PLAIN = "just some flat prose with no markdown headings whatsoever here"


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


# --- Per-document selection (#4) ---------------------------------------------


def test_select_uses_collection_strategy_by_default():
    chunker, name = select_chunker({"chunk_strategy": "markdown_structure"}, {}, MD)
    assert name == "markdown_structure"
    assert isinstance(chunker, MarkdownStructure)


def test_select_per_document_override_wins_over_collection():
    # Collection says sliding_window, but the document overrides to markdown_structure.
    chunker, name = select_chunker(
        {"chunk_strategy": "sliding_window"},
        {DOC_STRATEGY_KEY: "markdown_structure"},
        MD,
    )
    assert name == "markdown_structure"
    assert isinstance(chunker, MarkdownStructure)


def test_select_override_applies_params():
    chunker, name = select_chunker(
        {"chunk_strategy": "sliding_window"},
        {DOC_STRATEGY_KEY: "contextual_headings", DOC_PARAMS_KEY: {"heading_max": 3}},
        MD,
    )
    assert name == "contextual_headings"
    assert isinstance(chunker, ContextualHeadings)
    assert chunker.heading_max == 3


def test_select_unknown_override_fails_loud():
    with pytest.raises(ValueError, match="unknown chunk_strategy"):
        select_chunker({}, {DOC_STRATEGY_KEY: "nope"}, MD)


def test_select_auto_override_is_rejected():
    with pytest.raises(ValueError, match="auto"):
        select_chunker({}, {DOC_STRATEGY_KEY: "auto"}, MD)


def test_select_auto_picks_contextual_for_structured_doc():
    # Structured doc, few headings → highest-priority contextual_headings fits.
    chunker, name = select_chunker({"chunk_strategy": "auto"}, {}, MD)
    assert name == "contextual_headings"
    assert isinstance(chunker, ContextualHeadings)


def test_select_auto_falls_back_to_markdown_when_headings_dense():
    many = "\n".join(f"# H{i}\nbody{i}" for i in range(60))
    chunker, name = select_chunker({"chunk_strategy": "auto", "heading_max": 40}, {}, many)
    assert name == "markdown_structure"


def test_select_auto_falls_back_to_sliding_window_for_flat_prose():
    chunker, name = select_chunker({"chunk_strategy": "auto"}, {}, PLAIN)
    assert name == "sliding_window"
    assert isinstance(chunker, SlidingWindow)


def test_validate_chunk_config_accepts_auto():
    # "auto" is valid at collection-create time even though get_chunker alone rejects it.
    validate_chunk_config({"chunk_strategy": "auto"})
    with pytest.raises(ValueError, match="unknown chunk_strategy"):
        validate_chunk_config({"chunk_strategy": "nonsense"})
