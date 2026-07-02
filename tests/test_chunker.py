"""Chunker unit tests."""

import pytest

from ragstore.chunker import chunk_text


def test_empty_text_yields_no_chunks():
    assert chunk_text("") == []
    assert chunk_text("   \n  ") == []


def test_short_text_is_single_chunk():
    assert chunk_text("hello world", chunk_size=500) == ["hello world"]


def test_splits_with_overlap():
    words = " ".join(str(i) for i in range(10))
    chunks = chunk_text(words, chunk_size=4, chunk_overlap=1)
    # step = 3 → starts at 0,3,6; the third chunk reaches the end and stops.
    assert chunks == ["0 1 2 3", "3 4 5 6", "6 7 8 9"]


def test_no_overlap():
    words = " ".join(str(i) for i in range(6))
    chunks = chunk_text(words, chunk_size=3, chunk_overlap=0)
    assert chunks == ["0 1 2", "3 4 5"]


def test_invalid_params_fail_loud():
    with pytest.raises(ValueError):
        chunk_text("a b c", chunk_size=0)
    with pytest.raises(ValueError):
        chunk_text("a b c", chunk_size=3, chunk_overlap=3)


def test_url_dense_text_respects_hard_char_cap():
    """Regression (2026-07-02): word-count chunking underestimates tokens for
    link/URL-dense documents (a markdown link is 1 'word' but 30-50 tokens) —
    a 200-word chunk hit 1021 tokens and the 512-token embedding window
    rejected it. Every chunk must respect a hard character cap."""
    link = "[Policy](https://github.com/example/handbook/blob/master/Employment/Some-Very-Long-Policy-Name.md)"
    text = " ".join(link for _ in range(200))
    chunks = chunk_text(text, chunk_size=200, chunk_overlap=40)
    assert chunks, "chunks produced"
    assert all(len(c) <= 1200 for c in chunks), "hard char cap enforced"
    # No content lost: all links accounted for across chunks (overlap allowed).
    assert sum(c.count("[Policy]") for c in chunks) >= 200


def test_single_overlong_word_is_hard_split():
    blob = "x" * 5000
    chunks = chunk_text(blob, chunk_size=200, chunk_overlap=0)
    assert all(len(c) <= 1200 for c in chunks)
    assert "".join(chunks) == blob
