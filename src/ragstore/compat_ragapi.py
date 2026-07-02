"""rag_api-compatible HTTP surface.

A thin adapter that exposes the endpoints of danny-avila/rag_api on top of ragstore,
so consumers built for that API (e.g. LibreChat) can point at ragstore drop-in. It maps
rag_api's concepts onto ragstore's richer model:

    rag_api ``entity_id``  →  ragstore collection (created on demand)
    rag_api ``file_id``    →  ragstore document ``external_id``

The full-featured native API lives under ``/v1`` (see app.py). These compat routes are
intentionally text-in: rag_api's binary file upload / extraction (``/embed`` of a PDF,
``/text``) is out of scope — extraction is figmark's job upstream — so binary uploads
return 415 and ``/text`` returns 501, both with a clear pointer.
"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, File, Form, HTTPException, Query, Request, UploadFile
from fastapi.responses import JSONResponse
from pydantic import BaseModel

from ragstore.service import RagService

DEFAULT_ENTITY = "public"
# Content that we accept as already-extracted text on the compat /embed path.
_TEXT_SUFFIXES = (".txt", ".md", ".markdown", ".text")
_TEXT_CONTENT_TYPES = ("text/", "application/json", "application/markdown")


def _svc(request: Request) -> RagService:
    return request.app.state.service


class QueryBody(BaseModel):
    query: str
    file_id: str
    k: int = 4
    entity_id: str | None = None


class QueryMultipleBody(BaseModel):
    query: str
    file_ids: list[str]
    k: int = 4
    entity_id: str | None = None


class DeleteDocsBody(BaseModel):
    document_ids: list[str]
    entity_id: str | None = None


def _to_documents(chunks: list[dict[str, Any]]) -> list[list[Any]]:
    """ragstore chunks → rag_api's list[[Document, score]] shape."""
    out: list[list[Any]] = []
    for c in chunks:
        metadata = dict(c.get("metadata") or {})
        metadata.update(
            {
                "document_external_id": c["document_external_id"],
                "source_uri": c.get("source_uri"),
                "location": c.get("location"),
                "title": c.get("title"),
            }
        )
        out.append([{"page_content": c["text"], "metadata": metadata}, c["score"]])
    return out


def _looks_like_text(upload: UploadFile) -> bool:
    name = (upload.filename or "").lower()
    ctype = (upload.content_type or "").lower()
    if name.endswith(_TEXT_SUFFIXES):
        return True
    return any(ctype.startswith(t) for t in _TEXT_CONTENT_TYPES)


def build_compat_router() -> APIRouter:
    router = APIRouter(tags=["rag_api-compat"])

    @router.get("/health")
    async def health():
        # Cheap liveness, rag_api-shaped. Real readiness (deps) is /ready.
        return {"status": "UP"}

    @router.get("/ids")
    async def list_ids(request: Request, entity_id: str = Query(default=DEFAULT_ENTITY)):
        svc = _svc(request)
        cid = await svc.ensure_collection(entity_id)
        docs = await svc.list_documents(cid, None, limit=100_000, offset=0)
        return [d["external_id"] for d in docs]

    @router.get("/documents")
    async def get_documents(
        request: Request,
        ids: list[str] = Query(default_factory=list),
        entity_id: str = Query(default=DEFAULT_ENTITY),
    ):
        svc = _svc(request)
        cid = await svc.ensure_collection(entity_id)
        docs = await svc.list_documents(cid, None, limit=100_000, offset=0)
        wanted = set(ids)
        return [
            {"id": d["external_id"], "metadata": d["metadata"]}
            for d in docs
            if not wanted or d["external_id"] in wanted
        ]

    @router.delete("/documents")
    async def delete_documents(request: Request, body: DeleteDocsBody):
        svc = _svc(request)
        cid = await svc.ensure_collection(body.entity_id or DEFAULT_ENTITY)
        deleted = 0
        for ext in body.document_ids:
            if await svc.delete(cid, ext):
                deleted += 1
        return {"message": f"Documents deleted: {deleted}"}

    @router.post("/query")
    async def query(request: Request, body: QueryBody):
        svc = _svc(request)
        cid = await svc.ensure_collection(body.entity_id or DEFAULT_ENTITY)
        result = await svc.query(
            collection_ids=[cid],
            text=body.query,
            k=body.k,
            filters={"document_external_id": body.file_id},
        )
        return _to_documents(result["chunks"])

    @router.post("/query_multiple")
    async def query_multiple(request: Request, body: QueryMultipleBody):
        svc = _svc(request)
        cid = await svc.ensure_collection(body.entity_id or DEFAULT_ENTITY)
        # Weaviate filters match a single external_id; over-fetch then trim to the set.
        wanted = set(body.file_ids)
        fetch = min(max(body.k * max(len(wanted), 1), body.k), 500)
        result = await svc.query(collection_ids=[cid], text=body.query, k=fetch)
        chunks = [c for c in result["chunks"] if c["document_external_id"] in wanted]
        return _to_documents(chunks[: body.k])

    @router.post("/embed")
    async def embed(
        request: Request,
        file_id: str = Form(...),
        file: UploadFile = File(...),
        entity_id: str = Form(default=DEFAULT_ENTITY),
    ):
        svc = _svc(request)
        if not _looks_like_text(file):
            raise HTTPException(
                status_code=415,
                detail=(
                    "ragstore is text-in: this compat endpoint accepts already-extracted "
                    "text/markdown only. For PDFs/Office docs, extract with figmark first "
                    "(see tools/figmark_ingest.py) then upload the markdown."
                ),
            )
        raw = await file.read()
        try:
            content = raw.decode("utf-8")
        except UnicodeDecodeError as exc:
            raise HTTPException(status_code=415, detail=f"file is not UTF-8 text: {exc}") from exc
        cid = await svc.ensure_collection(entity_id)
        await svc.ingest(cid, file_id, content, {"filename": file.filename})
        return {
            "status": True,
            "message": "Document embedded",
            "file_id": file_id,
            "filename": file.filename,
            "known_type": file.content_type,
        }

    @router.post("/text")
    async def extract_text():
        return JSONResponse(
            status_code=501,
            content={
                "detail": (
                    "text extraction is not part of ragstore (it is text-in). Use figmark "
                    "(POST /v1/convert) for extraction, e.g. via tools/figmark_ingest.py."
                )
            },
        )

    return router
