# Configuration

All configuration is environment-driven and **fail-loud**: a missing required value raises
at startup with a clear message. See `.env.example`.

| Variable | Required | Description |
|---|---|---|
| `RAGSTORE_API_KEY` | yes | Bearer token for inbound auth. |
| `SQLITE_PATH` | yes | Path to the SQLite file (on a volume). |
| `EMBEDDING_BASE_URL` | yes | OpenAI-compatible embeddings endpoint (`/embeddings`). |
| `EMBEDDING_MODEL` | yes | Embedding model name. |
| `EMBEDDING_API_KEY` | yes | Bearer key for the embedding endpoint. |
| `EMBEDDING_DIM` | yes | Model output dimension (asserted at index time — mismatch fails loud). |
| `CHUNK_DEFAULT_STRATEGY` | no | Default chunking strategy for new collections (default `sliding_window`). |
| `LLM_BASE_URL` | when generating | OpenAI-compatible chat endpoint (`/chat/completions`). |
| `LLM_MODEL` | when generating | Chat model name. |
| `LLM_API_KEY` | when generating | Bearer key for the chat endpoint. |
| `WEAVIATE_HTTP_HOST` / `WEAVIATE_HTTP_PORT` | no | Weaviate HTTP (default `localhost:8080`). |
| `WEAVIATE_GRPC_HOST` / `WEAVIATE_GRPC_PORT` | no | Weaviate gRPC (default `localhost:50051`). |
| `WEAVIATE_API_KEY` | no | If your Weaviate requires auth. |
| `WEAVIATE_STARTUP_TIMEOUT` | no | Seconds to retry the initial Weaviate connect at startup before failing loud (default `60`; `0` = single attempt). |
| `WEAVIATE_STARTUP_BACKOFF` | no | Seconds between startup connect attempts (default `2`). |
| `RAGSTORE_HOST` / `RAGSTORE_PORT` | no | Bind address/port (default `0.0.0.0:8810`). |

The embedding and LLM providers are **never named in code** — any OpenAI-compatible endpoint
works (hosted or local).

## Config vs secrets

Configuration follows [12-factor](https://12factor.net/config): everything comes from the
environment. Secrets are treated differently from ordinary config — they can be supplied
**out of band via a file** instead of an env value.

Every secret has a `<NAME>_FILE` variant that reads the value from a file path (the value is
read and stripped of surrounding whitespace). This is the Docker/Kubernetes **secret-file**
pattern — mount the secret as a file and point the `_FILE` var at it, so the plaintext never
lives in an env var, shell history, or `docker inspect`. It matches the convention figmark
already uses (`FIGMARK_API_KEY_FILE`).

| Secret | Inline | File variant |
|---|---|---|
| Inbound Bearer key | `RAGSTORE_API_KEY` | `RAGSTORE_API_KEY_FILE` |
| Embedding provider key | `EMBEDDING_API_KEY` | `EMBEDDING_API_KEY_FILE` |
| LLM provider key | `LLM_API_KEY` | `LLM_API_KEY_FILE` |
| Weaviate key | `WEAVIATE_API_KEY` | `WEAVIATE_API_KEY_FILE` |

Rules (**fail loud**):
- Setting **both** the inline value and its `_FILE` variant raises at startup (ambiguous).
- A `_FILE` pointing at a missing/empty file raises at startup.
- A **required** secret (`RAGSTORE_API_KEY`, `EMBEDDING_API_KEY`) with neither value nor file
  still raises the normal required-field error.

Non-secret config (hosts, ports, model names, dimensions, chunk defaults, embedding prefixes)
has real defaults in `.env.example` and is **not** file-indirected. For production, mount
secret files (Docker/K8s secrets) or source them from a secrets manager — see
[SECURITY.md](../SECURITY.md).

## Per-collection config

A collection's `config` (set at `POST /v1/collections`) overrides deployment defaults and is
validated at create time (fail loud). Keys: `chunk_strategy`, `chunk_size`, `chunk_overlap`,
`max_chunk_chars`, `heading_max` (for `contextual_headings`), `hybrid`, `embedding_model`,
`embedding_dim`.

**Chunking strategies** (`chunk_strategy`):
- `sliding_window` — word window + overlap with a hard char cap. Robust default; always applies.
- `markdown_structure` — split on markdown headings into sections (oversized sections are
  sub-split); the heading trail is stored per chunk. For structured documents.
- `contextual_headings` — like `markdown_structure`, but each chunk is prefixed with the
  document title, path, and heading trail ("context to the context"). Best for short/medium
  structured docs; not applied to documents with more than `heading_max` headings.

`chunk_size` is in **words** and must fit the embedding model's token window (≈1.5–2 tokens/word);
raise it for larger-context models. Note the context prefix in `contextual_headings` also counts
toward that budget.

### Per-document strategy selection

The effective strategy for a document is resolved with this **precedence**:

1. **Explicit per-document override** — `POST /v1/collections/{id}/documents` accepts an
   optional `chunk_strategy` (a concrete strategy name, not `"auto"`) plus `chunk_params`.
   Validated at request time (unknown/invalid → **400**). Highest precedence.
2. **Collection `chunk_strategy`** — may be the literal **`"auto"`**, which picks a strategy
   per document at index time using each strategy's `fits()` in a deterministic priority
   order: `contextual_headings → markdown_structure → sliding_window` (the last always fits).
3. **Deployment default** — `CHUNK_DEFAULT_STRATEGY` (default `sliding_window`).

The chosen strategy is recorded on each chunk's `location.strategy` (observability). An
explicit override is stored with the document, so it is re-applied on **reindex**; `"auto"`
re-runs the deterministic selector (same input → same choice). Changing a document's effective
strategy changes its chunk boundaries — **reindex** the collection (or re-upsert the document)
to apply it.
