# ADR 0001 — Build ragstore rather than adopt danny-avila/rag_api

- **Status:** Accepted
- **Date:** 2026-07-06
- **Context issue:** [#2](https://github.com/Ztein/ragstore/issues/2)

## Context

[danny-avila/rag_api](https://github.com/danny-avila/rag_api) — the RAG service behind
LibreChat — occupies the same category as ragstore: a source-agnostic Python/FastAPI
retrieval service that owns chunking and embeddings. Before investing further in ragstore we
had to decide whether to **adopt/extend rag_api**, **borrow specific ideas**, or **keep
building ragstore**, and record why.

### Snapshot of rag_api

- Python / FastAPI; **PostgreSQL + pgvector** (also Mongo Atlas).
- Owns chunking + embedding; many embedding providers via `EMBEDDINGS_PROVIDER`
  (OpenAI / Azure / HF / Ollama / Bedrock / Google).
- ID-based (`file_id`), multi-**collection** (`COLLECTION_NAME`), async ingestion, batched
  embeddings, distance-threshold filtering (`RAG_DISTANCE_THRESHOLD`), optional JWT auth.
- **Pure retrieval** — no generation. **No hybrid search.** **No reranking.** **No
  fine-grained ACL / security trimming.**

### How ragstore differs

| Dimension | rag_api | ragstore |
|---|---|---|
| Vector store | pgvector / Mongo | Weaviate (multi-tenant) + SQLite registry/queue |
| Keyword/hybrid | vector-only | semantic / keyword / **hybrid** (native BM25+vector) |
| Generation | none | optional `generate` (LLM) → answer + citations |
| Providers | many built-in | single OpenAI-compatible convention (`EMBEDDING_*`/`LLM_*`) |
| ACL/classification | none | metadata schema + query-time `principal` security-trimming |
| Idempotency | `file_id` management | `version_token` skip-if-unchanged, reindex, delete-by-filter |
| Chunking | fixed | pluggable strategies + per-document / `auto` selection |
| Auth | optional JWT | Bearer (required in HTTP mode), constant-time compare |

## Decision

**Keep building ragstore.** Borrow proven ideas from rag_api; do not adopt or fork it.

## Rationale

- **The differentiators are load-bearing, and absent from rag_api.** Hybrid (BM25+vector)
  retrieval, generation with citations, and ACL/classification with query-time principal
  trimming are core to ragstore's PRD (a two-way, access-controlled retrieval component).
  None exist in rag_api; adding them would mean a heavy fork of a project whose owners have
  a different scope (retrieval-only for LibreChat).
- **Store fit.** Weaviate gives native multi-tenancy (one tenant per collection) and native
  hybrid search in one query. Reaching parity on pgvector would mean bolting on a separate
  keyword index and merge logic — rebuilding what Weaviate provides.
- **Control over the interface.** ragstore's value is the interface contract (collections
  lifecycle, `version_token` idempotency, metadata/ACL filtering, citations). Owning it beats
  inheriting rag_api's `file_id`/`entity_id` model and schema.
- **Lock-in / migration cost.** Adopting rag_api means its pgvector schema and provider
  abstraction; migrating our existing Weaviate + SQLite design onto it is pure cost with no
  feature gain. We instead keep a **rag_api-compatible API at the service root** so existing
  rag_api consumers can repoint at ragstore with little/no change (see
  [migration-from-rag_api.md](../migration-from-rag_api.md)) — interoperability without
  adopting the implementation.
- **Maturity trade-off, accepted.** rag_api is more mature and has a larger community. We
  accept owning more surface area in exchange for control over the exact retrieval/ACL model
  we need, and we keep the compat layer to lower switching cost for their users.

## Ideas borrowed from rag_api

- **Distance/score threshold** filtering — present as `min_score` on `/v1/query`.
- **Batched embedding** calls — present (100 inputs/request) to stay under provider payload caps.
- **`file_id`/`entity_id` mental model** — mirrored by the compat root API (`entity_id` →
  collection, `file_id` → `external_id`).
- **Provider matrix** as a future reference for which OpenAI-compatible endpoints to validate
  against (kept as documentation, not built-in provider adapters — ragstore stays single-convention).

## Consequences

- We continue to maintain chunking, embeddings, the vector/keyword index, and generation
  ourselves, against real dependencies (no fakes), per the project principles.
- The rag_api-compat layer must be kept working (it is covered by tests) so the "interoperate,
  don't adopt" stance holds.
- Revisit if rag_api gains native hybrid + ACL/trimming and our maintenance cost outweighs the
  control benefit.
