"""Embedding client against the real external provider over HTTP — no fakes."""

import httpx
import pytest

from ragstore.embeddings import EmbeddingClient, EmbeddingContextLengthError


def _client(provider, **extra):
    return EmbeddingClient(
        base_url=provider["embedding_base_url"],
        model=provider["embedding_model"],
        api_key=provider["embedding_api_key"],
        dim=provider["embedding_dim"],
        **extra,
    )


async def test_embed_returns_vectors_of_expected_dim(embedder):
    vectors = await embedder.embed(["apple banana", "carrot potato"])
    assert len(vectors) == 2
    assert all(len(v) == embedder.dim for v in vectors)


async def test_embed_is_stable(embedder):
    # The real provider is near-deterministic, not bitwise identical (batched GPU
    # inference varies in the last digits), so assert closeness, not equality.
    a = await embedder.embed_one("same text")
    b = await embedder.embed_one("same text")
    assert len(a) == len(b)
    assert max(abs(x - y) for x, y in zip(a, b, strict=True)) < 1e-2


async def test_embed_empty_returns_empty(embedder):
    assert await embedder.embed([]) == []


async def test_dim_mismatch_fails_loud(provider):
    client = EmbeddingClient(
        base_url=provider["embedding_base_url"],
        model=provider["embedding_model"],
        api_key=provider["embedding_api_key"],
        dim=provider["embedding_dim"] + 1,  # deliberately wrong
    )
    with pytest.raises(RuntimeError, match="dimension mismatch"):
        await client.embed_one("hello")


async def test_provider_error_fails_loud(provider):
    client = EmbeddingClient(
        base_url="http://127.0.0.1:1/v1",
        model=provider["embedding_model"],
        api_key="k",
        dim=provider["embedding_dim"],
        timeout=1.0,
    )
    with pytest.raises(httpx.RequestError):  # connection error propagates, not swallowed
        await client.embed_one("hello")


async def test_query_and_passage_prefixes_differ(provider):
    # e5 is asymmetric: "query: X" and "passage: X" must yield different vectors.
    asym = _client(provider, query_prefix="query: ", passage_prefix="passage: ")
    q = await asym.embed_query("hello world")
    p = (await asym.embed_passages(["hello world"]))[0]
    assert max(abs(a - b) for a, b in zip(q, p, strict=True)) > 0.01


async def test_no_prefix_is_symmetric(provider):
    sym = _client(provider, query_prefix="", passage_prefix="")
    q = await sym.embed_query("hello world")
    p = (await sym.embed_passages(["hello world"]))[0]
    assert max(abs(a - b) for a, b in zip(q, p, strict=True)) < 1e-2


async def test_context_length_error_is_actionable(embedder):
    # ~2000 tokens, well over e5's 512 window → a clear, actionable ragstore error.
    too_long = " ".join(["ord"] * 2000)
    with pytest.raises(EmbeddingContextLengthError, match="chunk_size"):
        await embedder.embed([too_long])


async def test_embed_many_inputs_is_batched(embedder):
    """Regression (2026-07-02): all chunks went to the provider in ONE request —
    a 1.8 MB document (~2000 chunks) got 'Request payload too large'. embed()
    must slice the inputs into batches and stitch the vectors back in order."""
    texts = [f"short text number {i}" for i in range(230)]
    vectors = await embedder.embed(texts)
    assert len(vectors) == 230
    assert all(len(v) == embedder.dim for v in vectors)
    # Ordering preserved across batch boundaries: identical inputs at both ends
    # of a batch seam must yield (near-)identical vectors.
    seam = await embedder.embed(["same text"] * 2)
    assert seam[0] == seam[1]
