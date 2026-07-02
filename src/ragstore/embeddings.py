"""Embedding client — component-owned, external OpenAI-compatible provider.

Fail loud: any non-200 from the provider, or a returned vector whose dimension does
not match ``EMBEDDING_DIM``, raises. No fallback to a local model.
"""

from __future__ import annotations

import httpx

from ragstore.config import Settings


class EmbeddingContextLengthError(RuntimeError):
    """The input exceeded the embedding model's context window (actionable)."""


class EmbeddingClient:
    def __init__(
        self,
        base_url: str,
        model: str,
        api_key: str,
        dim: int,
        timeout: float = 60.0,
        query_prefix: str = "",
        passage_prefix: str = "",
    ) -> None:
        self._url = base_url.rstrip("/") + "/embeddings"
        self._model = model
        self._api_key = api_key
        self._dim = dim
        self._timeout = timeout
        self._query_prefix = query_prefix
        self._passage_prefix = passage_prefix

    @classmethod
    def from_settings(cls, settings: Settings) -> EmbeddingClient:
        return cls(
            base_url=settings.embedding_base_url,
            model=settings.embedding_model,
            api_key=settings.embedding_api_key,
            dim=settings.embedding_dim,
            query_prefix=settings.embedding_query_prefix,
            passage_prefix=settings.embedding_passage_prefix,
        )

    @property
    def dim(self) -> int:
        return self._dim

    # Providers cap the request body ('Request payload too large' from Berget at
    # ~1000+ chunks in one call). Slice big inputs; vectors are stitched in order.
    BATCH_SIZE = 100

    async def embed(self, texts: list[str]) -> list[list[float]]:
        """Embed raw texts (no prefix). Use embed_passages/embed_query for asymmetric models."""
        if not texts:
            return []
        vectors: list[list[float]] = []
        for i in range(0, len(texts), self.BATCH_SIZE):
            vectors.extend(await self._embed_batch(texts[i : i + self.BATCH_SIZE]))
        return vectors

    async def _embed_batch(self, texts: list[str]) -> list[list[float]]:
        async with httpx.AsyncClient(timeout=self._timeout) as client:
            resp = await client.post(
                self._url,
                json={"model": self._model, "input": texts},
                headers={"Authorization": f"Bearer {self._api_key}"},
            )
        if resp.status_code != 200:
            body = resp.text[:500]
            if resp.status_code == 400 and "context length" in body.lower():
                raise EmbeddingContextLengthError(
                    "an input exceeded the embedding model's context window "
                    f"(model={self._model}): {body}. Lower the collection's chunk_size, "
                    "or use a larger-context embedding model."
                )
            raise RuntimeError(f"embedding provider returned {resp.status_code}: {body}")
        data = resp.json()["data"]
        vectors = [d["embedding"] for d in sorted(data, key=lambda d: d["index"])]
        if len(vectors) != len(texts):
            raise RuntimeError(
                f"embedding provider returned {len(vectors)} vectors for {len(texts)} inputs"
            )
        for v in vectors:
            if len(v) != self._dim:
                raise RuntimeError(
                    f"embedding dimension mismatch: expected {self._dim}, got {len(v)}"
                )
        return vectors

    async def embed_passages(self, texts: list[str]) -> list[list[float]]:
        """Embed documents/chunks (applies the passage prefix)."""
        return await self.embed([self._passage_prefix + t for t in texts])

    async def embed_query(self, text: str) -> list[float]:
        """Embed a query (applies the query prefix)."""
        return (await self.embed([self._query_prefix + text]))[0]

    async def embed_one(self, text: str) -> list[float]:
        return (await self.embed([text]))[0]
