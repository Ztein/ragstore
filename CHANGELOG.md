# Changelog

All notable changes to this project are documented here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and the project adheres to
[Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

## [0.4.1] - 2026-07-07

### Fixed
- **Cold-boot dependency race** (#8): ragstore no longer crash-loops when its Weaviate
  dependency is slow to come up (e.g. after a colima cold boot, where restart-policy
  starts don't honour compose `depends_on`). The startup connect is now a **bounded
  readiness wait**: it retries connect + `is_ready()` for `WEAVIATE_STARTUP_TIMEOUT`
  seconds (default 60; `WEAVIATE_STARTUP_BACKOFF` between attempts, default 2), logging
  each attempt. After the timeout it still **fails loud** with the same Weaviate error —
  a gate, not a fallback (no degraded mode). `WEAVIATE_STARTUP_TIMEOUT=0` keeps the old
  single-attempt behaviour.

## [0.4.0] - 2026-07-06

### Added
- **Pluggable chunking strategies** (#1): an abstract `ChunkingMethod` (with `chunk()` and a
  per-document `fits()`) + a registry, and three built-ins:
  - `sliding_window` — the robust word-window baseline (default).
  - `markdown_structure` — split on markdown headings into sections (heading trail in metadata).
  - `contextual_headings` — structure-aware chunks prefixed with the document title, path, and
    heading trail ("context to the context"); `fits()` bows out when a document has too many
    headings (`heading_max`, default 40).
  Chosen per collection via `config.chunk_strategy` (deployment default `CHUNK_DEFAULT_STRATEGY`);
  the strategy + its params are validated at collection-create time (unknown/invalid → 400).
- **Per-document chunking selection** (#4): `POST /v1/collections/{id}/documents` accepts an
  optional per-document `chunk_strategy` (+ `chunk_params`), validated at request time
  (unknown/invalid → 400) and highest precedence. A collection's `chunk_strategy` may be the
  literal `"auto"`, which picks a strategy per document via `fits()` in a deterministic
  priority order (`contextual_headings → markdown_structure → sliding_window`). The chosen
  strategy is recorded on each chunk's `location.strategy`; explicit overrides persist with
  the document so they survive `reindex`. Precedence: per-document override > collection
  `chunk_strategy` (may be `"auto"`) > `CHUNK_DEFAULT_STRATEGY`.
- **Secret files** (#5): every secret (`RAGSTORE_API_KEY`, `EMBEDDING_API_KEY`, `LLM_API_KEY`,
  `WEAVIATE_API_KEY`) also accepts a `<NAME>_FILE` variant that reads the value from a mounted
  file (Docker/Kubernetes secret-file pattern; the value is stripped). Setting both the inline
  value and its `_FILE` fails loud, as does a `_FILE` pointing at a missing/empty file. Config
  vs. secrets is now documented in `docs/configuration.md` and `SECURITY.md`, and `.env.example`
  separates the two.
- **Decision record**: `docs/decisions/0001-build-vs-adopt-rag_api.md` (#2) — documents the
  choice to keep building ragstore rather than adopt danny-avila/rag_api, with rationale and
  the ideas borrowed from it.

## [0.3.0] - 2026-07-03

### Added
- **Query `filters` are now applied** as a Weaviate `where` pre-filter. Scalar metadata
  fields are flattened into a filterable `metadata_kv` property at index time; top-level
  fields (`document_external_id`, `classification`, `source_uri`, `title`) filter on
  their own properties. Unsupported filter values (nested objects/arrays) return **400**
  instead of being silently ignored. Note: chunks indexed before 0.3.0 lack
  `metadata_kv` — run `POST /v1/collections/{id}/reindex` to make old documents
  metadata-filterable.
- **Job-queue observability:** `GET /v1/jobs?state=queued&limit=100` lists jobs in queue
  order (no payload). Unknown `state` → 400.
- **Worker heartbeat in `/ready`:** the response now includes
  `worker.{alive,last_heartbeat_at}`, and `/ready` returns **503** when the ingestion
  worker is not running — a dead worker is visible from the outside.
- **Asymmetric embeddings** (#3): configurable `EMBEDDING_QUERY_PREFIX` / `EMBEDDING_PASSAGE_PREFIX`
  applied to queries vs. passages. Default empty = symmetric (e.g. OpenAI). For e5 set
  `"query: "` / `"passage: "`; for instruction models (e5-instruct, NV-Embed/nemotron) put the
  query instruction in `EMBEDDING_QUERY_PREFIX`. Embeddings now use `embed_query` vs
  `embed_passages`; a question retrieves a differently-worded passage (validated against real e5).
- Actionable `EmbeddingContextLengthError` when an input exceeds the model's context window
  (names the model and points at `chunk_size`).

### Fixed
- Ingestion worker died on shared-connection transaction races; job claim is now an
  atomic `UPDATE…RETURNING` behind a store-wide lock and the worker loop survives
  per-iteration exceptions.
- Chunker enforces a hard character cap (900 chars) so URL-dense or token-dense text
  cannot exceed the embedding context window.
- Embedding calls are batched (100 inputs/request) so large documents no longer hit
  provider payload limits.
- Default `chunk_size` lowered from 500 to **200 words** (overlap 100→40) so a chunk fits
  the common 512-token embedding window. Real-document eval surfaced that 500 words of dense
  prose (~900 tokens) was rejected by the embedding provider (400 — over context length).
  Raise `chunk_size` per-collection for larger-context embedding models.

## [0.2.0] - 2026-07-02

### Added
- **rag_api-compatible API** at the service root (`/health`, `/ids`, `/documents`,
  `/query`, `/query_multiple`, `/embed`) so consumers built for
  [danny-avila/rag_api](https://github.com/danny-avila/rag_api) can point at ragstore
  drop-in. `entity_id` maps to a collection, `file_id` to a document `external_id`.
- **Versioned native API under `/v1`** — the full-featured ragstore surface (collections,
  async ingestion, hybrid query, generation, ACL) now lives under `/v1`.
- `GET /version` endpoint.
- `tools/figmark_ingest.py` — convert files with [figmark](https://github.com/Ztein/figmark)
  then ingest the markdown (dev tool, not part of the service image).
- `eval/` — a RAG eval harness that ingests the figmark corpus and reports recall@k.
- Apache-2.0 license; project docs, examples, and community-health files.

### Changed
- Root `GET /health` now returns `{"status":"UP"}` (rag_api-shaped). Readiness stays at
  `GET /ready` (`{"status":"ready"}`).
- Native routes moved from `/…` to `/v1/…` (breaking for any pre-0.2 native consumer).

## [0.1.0] - 2026-06-29

### Added
- Initial ragstore: standalone, source-agnostic RAG retrieval service. Weaviate
  (multi-tenant, native hybrid BM25+vector) + embedded SQLite (registry + async job queue),
  external OpenAI-compatible embeddings/LLM, Bearer auth, hardened Trivy-clean image.
