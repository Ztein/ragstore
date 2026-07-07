"""Weaviate store against a real Weaviate, with real embeddings — tenants, inserts,
hybrid search. No mocks/fakes: vectors come from the real embedding provider."""

import time
import uuid

import pytest
import pytest_asyncio
from weaviate.exceptions import WeaviateBaseError

from ragstore.weaviate_store import WeaviateStore

APPLE = "apple banana fruit salad sweet"
CARROT = "carrot potato onion vegetable stew"

# Same dev Weaviate the conftest fixtures use.
_LOCAL = dict(http_host="localhost", http_port=8080, grpc_host="localhost", grpc_port=50051)


@pytest_asyncio.fixture
async def vecs(embedder):
    apple, carrot = await embedder.embed([APPLE, CARROT])
    return {"apple": apple, "carrot": carrot}


def _chunk(ext, seq, text, vec, **extra):
    return {"document_external_id": ext, "seq": seq, "text": text, "vector": vec, **extra}


@pytest_asyncio.fixture
async def seeded(wstore, vecs):
    cid = uuid.uuid4().hex
    await wstore.ensure_tenant(cid)
    await wstore.add_chunks(
        cid,
        [
            _chunk(
                "doc-a",
                0,
                APPLE,
                vecs["apple"],
                title="Fruit",
                classification="public",
                acl_principals=["grp-1"],
                metadata={"source": "test", "year": 2024, "draft": True},
            ),
            _chunk(
                "doc-b",
                0,
                CARROT,
                vecs["carrot"],
                title="Veg",
                classification="internal",
                acl_principals=["grp-2"],
                metadata={"source": "other", "year": 2025, "draft": False},
            ),
        ],
    )
    return cid


async def test_ensure_tenant_and_count(wstore, vecs):
    cid = uuid.uuid4().hex
    await wstore.ensure_tenant(cid)
    await wstore.add_chunks(cid, [_chunk("d", 0, APPLE, vecs["apple"])])
    assert await wstore.count_chunks(cid) == 1


async def test_semantic_search_ranks_by_vector(wstore, seeded, vecs):
    results = await wstore.search([seeded], vector=vecs["apple"], text="", k=2, mode="semantic")
    assert results[0]["document_external_id"] == "doc-a"
    assert results[0]["score"] > results[1]["score"]
    assert results[0]["title"] == "Fruit"


async def test_keyword_search_matches_text(wstore, seeded, vecs):
    results = await wstore.search(
        [seeded], vector=vecs["apple"], text="carrot", k=2, mode="keyword"
    )
    assert results[0]["document_external_id"] == "doc-b"


# --- Startup readiness wait (#8) ---------------------------------------------


async def test_connect_succeeds_within_timeout_when_reachable():
    """Happy path: with a bounded wait, connect still succeeds immediately when the
    real Weaviate is up (no needless delay)."""
    store = WeaviateStore(**_LOCAL)
    try:
        await store.connect(timeout=10.0, backoff=0.5)
    except WeaviateBaseError as exc:
        pytest.skip(f"Weaviate not reachable at {_LOCAL['http_host']}: {exc}")
    try:
        assert await store.client.is_ready()
    finally:
        await store.close()


async def test_connect_fails_loud_after_startup_timeout(caplog):
    """Fail-loud gate: pointed at a real closed port, connect retries up to the bounded
    timeout and then raises the same Weaviate error — no degraded mode, no swallow."""
    # Ports 1/2: nothing listens (a real unreachable endpoint, not a fake/mock).
    store = WeaviateStore(http_host="127.0.0.1", http_port=1, grpc_host="127.0.0.1", grpc_port=2)
    start = time.monotonic()
    with caplog.at_level("WARNING", logger="ragstore.weaviate"):
        with pytest.raises(WeaviateBaseError):
            await store.connect(timeout=1.0, backoff=0.2)
    elapsed = time.monotonic() - start
    # It actually waited the bounded window rather than exiting on the first failure.
    assert elapsed >= 1.0
    # The slow boot is visible in the logs, not a silent loop.
    assert any("waiting for weaviate" in r.message.lower() for r in caplog.records)


async def test_hybrid_search_returns_scored_chunks(wstore, seeded, vecs):
    results = await wstore.search([seeded], vector=vecs["apple"], text="apple", k=2, mode="hybrid")
    assert results[0]["document_external_id"] == "doc-a"
    assert all("score" in r for r in results)


async def test_filter_by_classification(wstore, seeded, vecs):
    results = await wstore.search(
        [seeded],
        vector=vecs["apple"],
        text="",
        k=5,
        mode="semantic",
        filters={"classification": "internal"},
    )
    assert {r["document_external_id"] for r in results} == {"doc-b"}


async def test_filter_by_metadata_field(wstore, seeded, vecs):
    """The doclib repro: filters={"source": ...} must pre-filter, in every mode."""
    for mode in ("semantic", "keyword", "hybrid"):
        results = await wstore.search(
            [seeded],
            vector=vecs["apple"],
            text="apple carrot",
            k=5,
            mode=mode,
            filters={"source": "other"},
        )
        assert {r["document_external_id"] for r in results} == {"doc-b"}, mode


async def test_filter_by_numeric_and_bool_metadata(wstore, seeded, vecs):
    results = await wstore.search(
        [seeded], vector=vecs["apple"], text="", k=5, mode="semantic", filters={"year": 2024}
    )
    assert {r["document_external_id"] for r in results} == {"doc-a"}
    results = await wstore.search(
        [seeded], vector=vecs["apple"], text="", k=5, mode="semantic", filters={"draft": False}
    )
    assert {r["document_external_id"] for r in results} == {"doc-b"}


async def test_filters_combine_as_and(wstore, seeded, vecs):
    results = await wstore.search(
        [seeded],
        vector=vecs["apple"],
        text="",
        k=5,
        mode="semantic",
        filters={"source": "test", "classification": "public"},
    )
    assert {r["document_external_id"] for r in results} == {"doc-a"}
    results = await wstore.search(
        [seeded],
        vector=vecs["apple"],
        text="",
        k=5,
        mode="semantic",
        filters={"source": "test", "classification": "internal"},
    )
    assert results == []


async def test_filter_on_absent_field_returns_empty(wstore, seeded, vecs):
    results = await wstore.search(
        [seeded],
        vector=vecs["apple"],
        text="",
        k=5,
        mode="semantic",
        filters={"no_such_field": "x"},
    )
    assert results == []


async def test_filter_with_unsupported_value_raises(wstore, seeded, vecs):
    with pytest.raises(ValueError, match="unsupported filter value"):
        await wstore.search(
            [seeded],
            vector=vecs["apple"],
            text="",
            k=5,
            mode="semantic",
            filters={"source": {"nested": 1}},
        )


async def test_principal_security_trimming(wstore, seeded, vecs):
    results = await wstore.search(
        [seeded], vector=vecs["carrot"], text="", k=5, mode="semantic", principal="grp-1"
    )
    assert {r["document_external_id"] for r in results} == {"doc-a"}


async def test_min_score_can_return_empty(wstore, seeded, vecs):
    results = await wstore.search(
        [seeded], vector=vecs["apple"], text="", k=5, mode="semantic", min_score=2.0
    )
    assert results == []


async def test_delete_document_chunks(wstore, seeded, vecs):
    await wstore.delete_document_chunks(seeded, "doc-a")
    assert await wstore.count_chunks(seeded) == 1
    results = await wstore.search([seeded], vector=vecs["apple"], text="", k=5, mode="semantic")
    assert {r["document_external_id"] for r in results} == {"doc-b"}


async def test_delete_tenant_drops_everything(wstore, seeded):
    await wstore.delete_tenant(seeded)
    await wstore.ensure_tenant(seeded)
    assert await wstore.count_chunks(seeded) == 0
