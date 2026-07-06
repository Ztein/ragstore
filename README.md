# ragstore

[![License: Apache 2.0](https://img.shields.io/badge/License-Apache_2.0-blue.svg)](LICENSE)
[![Python](https://img.shields.io/badge/python-3.11%E2%80%933.13-blue.svg)](pyproject.toml)
[![API](https://img.shields.io/badge/API-rag__api--compatible-brightgreen.svg)](docs/migration-from-rag_api.md)

**A standalone, source-agnostic RAG retrieval service.** It owns chunking, embeddings, the
vector + keyword index, collections, retrieval, and optional generation — behind a clean
HTTP API. It does **not** crawl sources, convert files, or read live documents; that belongs
to the consuming application.

ragstore is **drop-in compatible with [danny-avila/rag_api](https://github.com/danny-avila/rag_api)**
(so existing consumers can repoint at it), and adds a fuller native API under `/v1`.

## Why ragstore

| | ragstore | danny-avila/rag_api |
|---|---|---|
| Hybrid search (BM25 + vector) | ✅ native (Weaviate) | ✗ vector-only |
| Generation with citations | ✅ optional (`generate`) | ✗ retrieval-only |
| Collections + async job queue | ✅ | partial (`COLLECTION_NAME`) |
| ACL / classification + principal trimming | ✅ from day one | ✗ |
| `version_token` skip-if-unchanged | ✅ | ✗ |
| rag_api-compatible endpoints | ✅ (root) | — |
| Hardened, Trivy-clean image | ✅ (no ML runtime) | — |

## Quickstart

```bash
docker compose up -d weaviate          # real Weaviate dependency
cp .env.example .env                   # fill in EMBEDDING_*/LLM_* + RAGSTORE_API_KEY
uv sync --extra dev
uv run python -m ragstore               # serves on :8810
```

Or run the whole thing (ragstore + Weaviate) with
[`examples/docker-compose.user.yml`](examples/docker-compose.user.yml). Then see
[`examples/quickstart.md`](examples/quickstart.md) for curl, or
[`examples/client.py`](examples/client.py) for a tiny Python client.

## API

Two surfaces, one service (Bearer auth on everything except `/health`, `/ready`, `/version`):

- **Native `/v1`** — the full feature set: `POST /v1/collections`, async ingestion
  (`POST /v1/collections/{id}/documents` → `job_id`, `GET /v1/jobs/{id}`, queue view via
  `GET /v1/jobs?state=queued`), hybrid retrieval with metadata pre-filters and optional
  generation (`POST /v1/query`), `reindex`, `delete-by-filter`, stats.
- **rag_api-compatible (root)** — `/health`, `/ids`, `/documents`, `/query`,
  `/query_multiple`, `/embed`. `entity_id` → collection, `file_id` → document.
  See [docs/migration-from-rag_api.md](docs/migration-from-rag_api.md).

Interactive docs at `/docs`; the schema is exported to
[`docs/openapi.json`](docs/openapi.json) (`make openapi`).

## Chunking

Pluggable strategies, chosen per collection **or per document**:

- `sliding_window` — robust word-window baseline (default); always applies.
- `markdown_structure` — split on markdown headings into sections.
- `contextual_headings` — structure-aware chunks prefixed with the document title/path +
  heading trail ("context to the context").

A collection's `chunk_strategy` may be `"auto"` to pick per document by fit
(`contextual_headings → markdown_structure → sliding_window`). A single document can override
via `chunk_strategy` (+ `chunk_params`) on `POST /v1/collections/{id}/documents`. Precedence:
per-document override > collection `chunk_strategy` (may be `"auto"`) > `CHUNK_DEFAULT_STRATEGY`.
Changing a document's effective strategy requires a **reindex**. See
[docs/configuration.md](docs/configuration.md#per-document-strategy-selection).

## Content extraction (figmark)

ragstore is text-in. For PDFs/Office docs, extract first with
[figmark](https://github.com/Ztein/figmark) — excellent, RAG-friendly markdown (figure
descriptions, table reconstruction, OCR) — then ingest. A tool is included:

```bash
uv run python -m tools.figmark_ingest --collection mydocs report.pdf
```

An eval harness ([`eval/`](eval/)) ingests the figmark corpus and reports recall@k
(`make eval`; results in [`docs/eval.md`](docs/eval.md)).

## Architecture

FastAPI + an in-process async ingestion worker, backed by **Weaviate** (multi-tenant, native
hybrid) and **embedded SQLite** (collections/documents registry + durable job queue).
Embeddings and the generation LLM are **external OpenAI-compatible endpoints** — no ML
runtime in the image. See [docs/architecture.md](docs/architecture.md) and
[docs/configuration.md](docs/configuration.md).

## Principles

Strict TDD · fail loudly · minimal/no fallbacks · **never mock or fake — tests run against a
real Weaviate, real SQLite, and the real provider** · hardened **Trivy-clean** image.
Tests run locally (no CI secrets) via the pre-push hook — see [CONTRIBUTING.md](CONTRIBUTING.md).

## Security

See [SECURITY.md](SECURITY.md). Report vulnerabilities via a private GitHub advisory.

## License

[Apache-2.0](LICENSE).
