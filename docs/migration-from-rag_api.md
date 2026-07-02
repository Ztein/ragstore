# Migrating from danny-avila/rag_api

ragstore exposes a **rag_api-compatible API at the service root**, so most consumers built
for [danny-avila/rag_api](https://github.com/danny-avila/rag_api) can point at ragstore with
little or no change. The full-featured ragstore API lives under `/v1`.

## Concept mapping

| rag_api | ragstore |
|---|---|
| `entity_id` (namespace, default `public`) | a **collection** (created on demand) |
| `file_id` | a document **`external_id`** |
| upload file → extract + embed | text-in **`/embed`** (see extraction note) |

## Endpoint compatibility (root)

| rag_api endpoint | ragstore | Notes |
|---|---|---|
| `GET /health` | ✅ `{"status":"UP"}` | readiness is `GET /ready` |
| `GET /ids?entity_id=` | ✅ | document external_ids in the collection |
| `GET /documents?ids=&entity_id=` | ✅ | metadata view |
| `DELETE /documents` `{document_ids,entity_id?}` | ✅ | |
| `POST /query` `{query,file_id,k,entity_id?}` | ✅ | returns `[[{page_content,metadata}, score]]` |
| `POST /query_multiple` `{query,file_ids,k}` | ✅ | scoped to the file_ids |
| `POST /embed` (multipart `file_id,file`) | ⚠️ **text/markdown only** | binary docs → **415** |
| `POST /text` (extract) | ❌ **501** | extraction is figmark's job |

## The one gap: binary file extraction

ragstore is deliberately **text-in** — it does not convert PDFs/Office docs. rag_api's
`/embed` of a binary file and `/text` are therefore not supported directly.

Use [figmark](https://github.com/Ztein/figmark) for extraction (it produces excellent,
RAG-friendly markdown — figure descriptions, table reconstruction, OCR), then ingest the
markdown. A ready-made tool is included:

```bash
FIGMARK_URL=…  FIGMARK_TOKEN=…  RAGSTORE_URL=…  RAGSTORE_API_KEY=… \
  uv run python -m tools.figmark_ingest --collection mydocs report.pdf
```

Or send already-extracted markdown to the compat `/embed` (a `.md`/`.txt` upload), or to the
native `POST /v1/collections/{id}/documents`.

## Why switch

Beyond parity, the native `/v1` API adds: **hybrid** (BM25+vector) search, optional
**generation with citations**, **collections lifecycle** + async job queue,
**ACL/classification** filtering and query-time principal trimming, and `version_token`
skip-if-unchanged idempotency. See [../README.md](../README.md).
