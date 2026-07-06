"""Service-level e2e: ingestion via the worker, query, generation — real stores."""

import pytest

from ragstore.service import NotFoundError

META = {"title": "Doc A", "source_uri": "https://x/a", "path": "/a.md", "classification": "public"}


async def _ingest(service, worker, cid, ext, content, meta=META, version="v1"):
    job_id = await service.upsert(cid, ext, content, meta, version)
    assert await worker.run_once() is True
    status = await service.get_job_status(job_id)
    assert status["state"] == "done", status
    return status


async def test_create_collection_and_stats(service):
    cid = await service.create_collection("docs")
    coll = await service.get_collection(cid)
    assert coll.name == "docs"
    assert coll.config["embedding_dim"] == service.settings.embedding_dim
    stats = await service.get_stats(cid)
    assert stats == {
        "id": cid,
        "name": "docs",
        "doc_count": 0,
        "chunk_count": 0,
        "last_ingested_at": None,
    }


async def test_dim_mismatch_fails_loud(service):
    with pytest.raises(ValueError, match="embedding_dim"):
        await service.create_collection("bad", {"embedding_dim": 1536})


async def test_upsert_indexes_and_query_finds(service, worker):
    cid = await service.create_collection("docs")
    status = await _ingest(service, worker, cid, "a", "apple banana fruit salad")
    assert status["chunks"] >= 1

    stats = await service.get_stats(cid)
    assert stats["doc_count"] == 1
    assert stats["chunk_count"] >= 1

    result = await service.query([cid], "apple banana fruit salad", k=3, mode="semantic")
    assert result["chunks"][0]["document_external_id"] == "a"


async def test_unchanged_version_is_noop(service, worker):
    cid = await service.create_collection("docs")
    await _ingest(service, worker, cid, "a", "hello world", version="v1")
    before = (await service.get_stats(cid))["chunk_count"]

    # Same version_token → no re-chunk/re-embed.
    job_id = await service.upsert(cid, "a", "totally different content", META, "v1")
    await worker.run_once()
    assert (await service.get_job_status(job_id))["state"] == "done"
    after = (await service.get_stats(cid))["chunk_count"]
    assert after == before
    # Stored content unchanged.
    doc = await service.sqlite.get_document(cid, "a")
    assert doc["content"] == "hello world"


async def test_changed_version_reindexes(service, worker):
    cid = await service.create_collection("docs")
    await _ingest(service, worker, cid, "a", "hello world", version="v1")
    await _ingest(service, worker, cid, "a", "carrot potato stew", version="v2")
    doc = await service.sqlite.get_document(cid, "a")
    assert doc["content"] == "carrot potato stew"
    result = await service.query([cid], "carrot potato stew", k=3, mode="semantic")
    assert result["chunks"][0]["document_external_id"] == "a"


async def test_delete_document(service, worker):
    cid = await service.create_collection("docs")
    await _ingest(service, worker, cid, "a", "apple banana")
    assert await service.delete(cid, "a") is True
    assert (await service.get_stats(cid))["chunk_count"] == 0
    assert (await service.get_stats(cid))["doc_count"] == 0


async def test_delete_by_filter(service, worker):
    cid = await service.create_collection("docs")
    await _ingest(service, worker, cid, "a", "x", {"path": "/root/a.md"})
    await _ingest(service, worker, cid, "b", "y", {"path": "/root/sub/b.md"})
    await _ingest(service, worker, cid, "c", "z", {"path": "/other/c.md"})
    deleted = await service.delete_by_filter(cid, {"path_prefix": "/root/"})
    assert set(deleted) == {"a", "b"}
    assert (await service.get_stats(cid))["doc_count"] == 1


async def test_list_documents_metadata_only(service, worker):
    cid = await service.create_collection("docs")
    await _ingest(service, worker, cid, "a", "apple banana")
    docs = await service.list_documents(cid)
    assert len(docs) == 1
    assert docs[0]["external_id"] == "a"
    assert "content" not in docs[0]
    assert docs[0]["metadata"]["title"] == "Doc A"


async def test_reindex(service, worker):
    cid = await service.create_collection("docs")
    await _ingest(service, worker, cid, "a", "apple banana")
    job_id = await service.reindex(cid)
    assert await worker.run_once() is True
    assert (await service.get_job_status(job_id))["state"] == "done"
    assert (await service.get_stats(cid))["chunk_count"] >= 1


async def test_min_score_honest_empty(service, worker):
    cid = await service.create_collection("docs")
    await _ingest(service, worker, cid, "a", "apple banana")
    result = await service.query([cid], "apple banana", k=3, mode="semantic", min_score=2.0)
    assert result["chunks"] == []


async def test_query_with_generation(service, worker):
    cid = await service.create_collection("docs")
    await _ingest(service, worker, cid, "a", "apple banana fruit")
    result = await service.query(
        [cid], "apple", k=3, mode="semantic", generate={"instructions": "Be terse."}
    )
    assert isinstance(result["answer"], str) and result["answer"].strip()
    assert result["citations"][0]["document_external_id"] == "a"
    assert result["chunks"]


async def test_unknown_collection_and_job_fail_loud(service):
    with pytest.raises(NotFoundError):
        await service.get_collection("nope")
    with pytest.raises(NotFoundError):
        await service.get_job_status("nope")
    with pytest.raises(NotFoundError):
        await service.query(["nope"], "x", k=1)


async def test_failed_job_records_error(service, worker, monkeypatch):
    cid = await service.create_collection("docs")

    async def boom(*a, **k):
        raise RuntimeError("embed exploded")

    monkeypatch.setattr(service.embeddings, "embed", boom)
    job_id = await service.upsert(cid, "a", "apple banana", META, "v1")
    await worker.run_once()
    status = await service.get_job_status(job_id)
    assert status["state"] == "failed"
    assert "embed exploded" in status["error"]


async def test_long_document_chunks_fit_embedding_window(service):
    # Regression: at the old 500-word default a single chunk exceeded the 512-token
    # embedding window and the provider rejected it (400). The default chunk_size must
    # keep chunks embeddable. ~600 words → several chunks, all embedded (no 400).
    cid = await service.create_collection("long")
    text = " ".join(
        [
            "Riksbanken",
            "höjer",
            "reporäntan",
            "för",
            "att",
            "dämpa",
            "inflationen",
            "i",
            "svensk",
            "ekonomi",
        ]
        * 60
    )
    n = await service.ingest(cid, "doc", text, {})
    assert n >= 2
    stats = await service.get_stats(cid)
    assert stats["chunk_count"] == n


async def test_asymmetric_retrieval_question_finds_statement(service, worker):
    # With e5 query/passage prefixes, a question retrieves the matching statement even
    # though the wording differs (validates asymmetric encoding end to end).
    cid = await service.create_collection("kb")
    await _ingest(service, worker, cid, "france", "The capital of France is Paris.", version="v1")
    await _ingest(service, worker, cid, "japan", "The capital of Japan is Tokyo.", version="v1")
    result = await service.query([cid], "Which city is the French capital?", k=2, mode="semantic")
    assert result["chunks"][0]["document_external_id"] == "france"


async def test_per_document_strategy_override_recorded_and_survives_reindex(service, worker):
    # Collection defaults to sliding_window; this document overrides to markdown_structure.
    cid = await service.create_collection("docs")
    md = "# Guide\nintro paragraph\n## Setup\ninstall the widget carefully now\n"
    job_id = await service.upsert(
        cid, "g", md, {"title": "Guide"}, "v1", chunk_strategy="markdown_structure"
    )
    assert await worker.run_once() is True
    assert (await service.get_job_status(job_id))["state"] == "done"

    res = await service.query([cid], "install the widget", k=3, mode="semantic")
    assert res["chunks"][0]["location"]["strategy"] == "markdown_structure"

    # The override is recorded on the document → reindex re-applies it (not the default).
    rjob = await service.reindex(cid)
    assert await worker.run_once() is True
    assert (await service.get_job_status(rjob))["state"] == "done"
    res2 = await service.query([cid], "install the widget", k=3, mode="semantic")
    assert res2["chunks"][0]["location"]["strategy"] == "markdown_structure"


async def test_auto_strategy_selects_per_document(service, worker):
    # "auto" picks per document: structured → contextual_headings, flat prose → sliding_window.
    cid = await service.create_collection("mixed", {"chunk_strategy": "auto"})
    md = "# Title\nintro\n## A\nalpha content lives here\n"
    flat = "plain flat prose about apples and oranges with no headings anywhere at all"
    await _ingest(service, worker, cid, "structured", md, meta={"title": "T"})
    await _ingest(service, worker, cid, "flat", flat, meta={"title": "F"})

    r_struct = await service.query(
        [cid], "alpha content", k=3, mode="semantic", filters={"document_external_id": "structured"}
    )
    assert r_struct["chunks"][0]["location"]["strategy"] == "contextual_headings"

    r_flat = await service.query(
        [cid], "apples and oranges", k=3, mode="semantic", filters={"document_external_id": "flat"}
    )
    assert r_flat["chunks"][0]["location"]["strategy"] == "sliding_window"


async def test_upsert_invalid_override_fails_loud(service):
    cid = await service.create_collection("docs")
    with pytest.raises(ValueError, match="unknown chunk_strategy"):
        await service.upsert(cid, "a", "hello world", META, "v1", chunk_strategy="nope")


async def test_worker_loop_survives_claim_exception(worker, monkeypatch):
    """Regression (2026-07-02): an exception in claim_next_job (outside the
    per-job try/except) killed the worker task permanently — every later job
    stayed 'queued' forever. The loop must log and keep polling."""
    import asyncio

    service = worker._service
    real_claim = service.sqlite.claim_next_job
    calls = {"n": 0}

    async def flaky_claim():
        calls["n"] += 1
        if calls["n"] == 1:
            raise RuntimeError("injected claim failure")
        return await real_claim()

    monkeypatch.setattr(service.sqlite, "claim_next_job", flaky_claim)

    worker.start()
    try:
        await asyncio.sleep(0.6)  # first poll raises; loop must survive
        assert not worker._task.done(), "worker task must survive a claim exception"
        assert calls["n"] >= 2, "worker kept polling after the failure"
    finally:
        await worker.stop()


async def test_unknown_chunk_strategy_fails_at_create(service):
    with pytest.raises(ValueError, match="unknown chunk_strategy"):
        await service.create_collection("bad", {"chunk_strategy": "nope"})


async def test_contextual_headings_strategy_e2e(service, worker):
    cid = await service.create_collection("kb", {"chunk_strategy": "contextual_headings"})
    md = (
        "# Employee Handbook\n"
        "## Vacation\nEmployees get 25 paid vacation days per year.\n"
        "## Remote work\nFully remote work is supported for all staff.\n"
    )
    await _ingest(service, worker, cid, "hb", md, {"title": "Handbook", "path": "/hr/hb.md"})
    result = await service.query([cid], "How many vacation days do employees get?", k=3)
    assert result["chunks"][0]["document_external_id"] == "hb"
    # the heading context is embedded into the stored chunk text
    assert any("Employee Handbook" in c["text"] for c in result["chunks"])
