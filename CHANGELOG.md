# Changelog

All notable changes to this project are documented here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and the project adheres to
[Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

### Added
- **Asymmetric embeddings** (#3): configurable `EMBEDDING_QUERY_PREFIX` / `EMBEDDING_PASSAGE_PREFIX`
  applied to queries vs. passages. Default empty = symmetric (e.g. OpenAI). For e5 set
  `"query: "` / `"passage: "`; for instruction models (e5-instruct, NV-Embed/nemotron) put the
  query instruction in `EMBEDDING_QUERY_PREFIX`. Embeddings now use `embed_query` vs
  `embed_passages`; a question retrieves a differently-worded passage (validated against real e5).
- Actionable `EmbeddingContextLengthError` when an input exceeds the model's context window
  (names the model and points at `chunk_size`).

### Fixed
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
