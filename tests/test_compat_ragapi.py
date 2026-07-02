"""rag_api-compatibility layer, e2e over the real stack (real Weaviate + real provider).

Ingestion here is synchronous (compat /embed uses service.ingest), so no worker needed.
"""

from httpx import ASGITransport, AsyncClient

from ragstore.app import create_app

APPLE = "apple banana fruit salad sweet"
CARROT = "carrot potato onion vegetable stew"


async def _embed(api, file_id, text, entity_id="public"):
    r = await api.post(
        "/embed",
        data={"file_id": file_id, "entity_id": entity_id},
        files={"file": (f"{file_id}.md", text.encode(), "text/markdown")},
    )
    assert r.status_code == 200, r.text
    return r.json()


async def test_health_is_up_and_public(service):
    app = create_app(service)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as anon:
        r = await anon.get("/health")
        assert r.status_code == 200
        assert r.json() == {"status": "UP"}


async def test_embed_then_query(api):
    body = await _embed(api, "doc-a", APPLE, entity_id="kb")
    assert body["status"] is True
    assert body["file_id"] == "doc-a"

    r = await api.post(
        "/query", json={"query": APPLE, "file_id": "doc-a", "k": 3, "entity_id": "kb"}
    )
    assert r.status_code == 200
    results = r.json()
    assert results, results
    doc, score = results[0]
    assert doc["page_content"]
    assert doc["metadata"]["document_external_id"] == "doc-a"
    assert isinstance(score, float)


async def test_query_multiple_scopes_to_file_ids(api):
    await _embed(api, "doc-a", APPLE, entity_id="kb")
    await _embed(api, "doc-b", CARROT, entity_id="kb")
    r = await api.post(
        "/query_multiple",
        json={"query": "vegetable stew", "file_ids": ["doc-b"], "k": 5, "entity_id": "kb"},
    )
    assert r.status_code == 200
    ids = {doc["metadata"]["document_external_id"] for doc, _ in r.json()}
    assert ids == {"doc-b"}


async def test_ids_and_documents_and_delete(api):
    await _embed(api, "doc-a", APPLE, entity_id="kb")
    await _embed(api, "doc-b", CARROT, entity_id="kb")

    ids = (await api.get("/ids", params={"entity_id": "kb"})).json()
    assert set(ids) == {"doc-a", "doc-b"}

    docs = (await api.get("/documents", params={"entity_id": "kb", "ids": ["doc-a"]})).json()
    assert [d["id"] for d in docs] == ["doc-a"]
    assert docs[0]["metadata"]["filename"] == "doc-a.md"

    d = await api.request(
        "DELETE", "/documents", json={"document_ids": ["doc-a"], "entity_id": "kb"}
    )
    assert d.status_code == 200
    assert "1" in d.json()["message"]
    assert set((await api.get("/ids", params={"entity_id": "kb"})).json()) == {"doc-b"}


async def test_binary_upload_is_415(api):
    r = await api.post(
        "/embed",
        data={"file_id": "scan", "entity_id": "kb"},
        files={"file": ("scan.pdf", b"%PDF-1.4 binary bytes", "application/pdf")},
    )
    assert r.status_code == 415
    assert "figmark" in r.json()["detail"]


async def test_text_extraction_is_501(api):
    r = await api.post("/text")
    assert r.status_code == 501
    assert "figmark" in r.json()["detail"]


async def test_compat_requires_auth(service):
    app = create_app(service)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as anon:
        assert (await anon.get("/ids")).status_code == 401
