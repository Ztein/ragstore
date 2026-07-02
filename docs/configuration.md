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
| `LLM_BASE_URL` | when generating | OpenAI-compatible chat endpoint (`/chat/completions`). |
| `LLM_MODEL` | when generating | Chat model name. |
| `LLM_API_KEY` | when generating | Bearer key for the chat endpoint. |
| `WEAVIATE_HTTP_HOST` / `WEAVIATE_HTTP_PORT` | no | Weaviate HTTP (default `localhost:8080`). |
| `WEAVIATE_GRPC_HOST` / `WEAVIATE_GRPC_PORT` | no | Weaviate gRPC (default `localhost:50051`). |
| `WEAVIATE_API_KEY` | no | If your Weaviate requires auth. |
| `RAGSTORE_HOST` / `RAGSTORE_PORT` | no | Bind address/port (default `0.0.0.0:8810`). |

The embedding and LLM providers are **never named in code** — any OpenAI-compatible endpoint
works (hosted or local).
