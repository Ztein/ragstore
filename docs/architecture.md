# Architecture

```
                 ┌───────────────────────────────────────────────┐
  consumer ────► │  ragstore API (FastAPI)                        │
  (Bearer)       │   • rag_api-compat routes  (root)              │
                 │   • native API            (/v1)                │──httpx──► EMBEDDING_BASE_URL (/embeddings)
                 │   • Bearer auth middleware                     │──httpx──► LLM_BASE_URL      (/chat/completions)
                 │   • in-process async ingestion worker          │
                 └───────┬───────────────────────────────┬───────┘
                         │ aiosqlite                      │ weaviate-client (http+grpc)
                         ▼                                ▼
              ┌────────────────────┐        ┌──────────────────────────────┐
              │  SQLite (volume)   │        │  Weaviate (official image)    │
              │  collections,      │        │  Chunk class, multi-tenant    │
              │  documents, jobs   │        │  vectors + BM25 hybrid         │
              └────────────────────┘        └──────────────────────────────┘
```

Only the **ragstore API image** is built and scanned by us. Weaviate runs from the official
image. Embeddings and the generation LLM are **external, OpenAI-compatible HTTP endpoints**
(no ML runtime in the image).

## Responsibilities

- **SQLite** — relational source of truth: collections, documents (content + metadata), and
  the durable ingestion **job queue** (single in-process asyncio worker, claimed atomically).
- **Weaviate** — one multi-tenant `Chunk` class; each ragstore collection is a tenant
  (clean isolation, drop-on-delete). `vectorizer: none` — we bring our own vectors. Native
  hybrid (BM25 + vector).
- **Worker** — per job: load doc → chunk → embed (batched httpx) → replace chunks
  transactionally → mark `done` with a chunk count. `version_token` unchanged → no-op.

## Data model

- `collections(id, name unique, config, created_at)`
- `documents(collection_id, external_id, version_token, content, metadata, …)` — metadata
  carries ACL/classification from day one (`title, source_uri, classification,
  acl_principals[], path, …`).
- `chunks` in Weaviate: `text`, BYO `vector`, `document_external_id`, `classification`,
  `acl_principals[]`, `metadata`.
- `jobs(id, type, state queued|running|done|failed, error, chunks, …)`.

## What ragstore does not own

Source crawling, **file conversion** (that's [figmark](https://github.com/Ztein/figmark),
upstream), live-document reads, and the ACL source of truth. See the PRD.
