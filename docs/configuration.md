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
| `RAGSTORE_HOST` / `RAGSTORE_PORT` | no | Bind address/port (default `0.0.0.0:8810`). |

The embedding and LLM providers are **never named in code** — any OpenAI-compatible endpoint
works (hosted or local).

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
