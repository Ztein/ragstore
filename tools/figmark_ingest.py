"""Ingest documents into ragstore, extracting text with **figmark** first.

ragstore itself is text-in (it does not convert files). figmark
(github.com/Ztein/figmark) is an excellent external PDF/Office → Markdown extractor
(figure descriptions, table reconstruction, OCR). This dev tool converts files via
figmark's `POST /v1/convert`, then upserts the resulting markdown into ragstore's
native `/v1` API. It is **not** part of the ragstore service image.

Config (env):
  FIGMARK_URL, FIGMARK_TOKEN            — figmark endpoint + bearer
  RAGSTORE_URL, RAGSTORE_API_KEY        — ragstore endpoint + bearer

Usage:
  uv run python -m tools.figmark_ingest --collection mydocs report.pdf paper.pdf
"""

from __future__ import annotations

import argparse
import os
import time
from pathlib import Path
from typing import Any

import httpx


class FigmarkError(RuntimeError):
    """figmark misconfigured or a conversion failed (fail loud, never partial)."""


class RagstoreError(RuntimeError):
    """ragstore misconfigured or a request failed."""


class FigmarkClient:
    def __init__(
        self, base_url: str | None = None, token: str | None = None, timeout: float = 600.0
    ):
        base_url = base_url if base_url is not None else os.environ.get("FIGMARK_URL", "")
        token = token if token is not None else os.environ.get("FIGMARK_TOKEN", "")
        if not base_url.strip():
            raise FigmarkError("FIGMARK_URL saknas — sätt den till figmark-tjänstens adress.")
        if not token.strip():
            raise FigmarkError("FIGMARK_TOKEN saknas — bearer-token till figmark krävs.")
        self.base_url = base_url.strip().rstrip("/")
        self.token = token.strip()
        self.timeout = timeout

    def ready(self) -> bool:
        try:
            resp = httpx.get(f"{self.base_url}/readyz", timeout=30.0)
        except httpx.HTTPError:
            return False
        return resp.status_code == 200

    def convert(self, path: Path | str) -> dict[str, Any]:
        path = Path(path)
        if not path.is_file():
            raise FigmarkError(f"file not found: {path}")
        headers = {"Authorization": f"Bearer {self.token}"}
        with path.open("rb") as fh:
            files = {"file": (path.name, fh, "application/octet-stream")}
            try:
                resp = httpx.post(
                    f"{self.base_url}/v1/convert",
                    headers=headers,
                    files=files,
                    data={"format": "json"},
                    timeout=self.timeout,
                )
            except httpx.HTTPError as exc:
                raise FigmarkError(f"figmark unreachable: {exc}") from exc
        if resp.status_code != 200:
            raise FigmarkError(f"figmark /v1/convert -> {resp.status_code}: {resp.text[:300]}")
        data = resp.json()
        if "markdown" not in data:
            raise FigmarkError(f"figmark response missing 'markdown' (keys: {sorted(data)})")
        return data


class RagstoreClient:
    def __init__(
        self, base_url: str | None = None, api_key: str | None = None, timeout: float = 60.0
    ):
        base_url = base_url if base_url is not None else os.environ.get("RAGSTORE_URL", "")
        api_key = api_key if api_key is not None else os.environ.get("RAGSTORE_API_KEY", "")
        if not base_url.strip():
            raise RagstoreError("RAGSTORE_URL saknas.")
        if not api_key.strip():
            raise RagstoreError("RAGSTORE_API_KEY saknas.")
        self.base_url = base_url.strip().rstrip("/")
        self.api_key = api_key.strip()
        self.timeout = timeout

    def _headers(self) -> dict[str, str]:
        return {"Authorization": f"Bearer {self.api_key}"}

    def _request(self, method: str, path: str, **kwargs) -> httpx.Response:
        resp = httpx.request(
            method,
            f"{self.base_url}{path}",
            headers=self._headers(),
            timeout=self.timeout,
            **kwargs,
        )
        if resp.status_code >= 400:
            raise RagstoreError(
                f"ragstore {method} {path} -> {resp.status_code}: {resp.text[:200]}"
            )
        return resp

    def ensure_collection(self, name: str) -> str:
        for coll in self._request("GET", "/v1/collections").json():
            if coll["name"] == name:
                return coll["id"]
        return self._request("POST", "/v1/collections", json={"name": name}).json()["id"]

    def upsert(
        self,
        collection_id: str,
        external_id: str,
        content: str,
        metadata: dict[str, Any],
        version_token: str | None = None,
    ) -> str:
        body = {
            "external_id": external_id,
            "content": content,
            "metadata": metadata,
            "version_token": version_token,
        }
        return self._request(
            "POST", f"/v1/collections/{collection_id}/documents", json=body
        ).json()["job_id"]

    def wait_for_job(self, job_id: str, timeout: float = 300.0, interval: float = 0.5) -> dict:
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            job = self._request("GET", f"/v1/jobs/{job_id}").json()
            if job["state"] == "done":
                return job
            if job["state"] == "failed":
                raise RagstoreError(f"ragstore job {job_id} failed: {job.get('error')}")
            time.sleep(interval)
        raise RagstoreError(f"ragstore job {job_id} timed out after {timeout}s")


def ingest_file(
    path: Path | str,
    collection: str,
    figmark: FigmarkClient | None = None,
    ragstore: RagstoreClient | None = None,
    external_id: str | None = None,
) -> dict[str, Any]:
    """figmark-convert `path`, then upsert its markdown into `collection`. Returns a summary."""
    figmark = figmark or FigmarkClient()
    ragstore = ragstore or RagstoreClient()
    path = Path(path)
    converted = figmark.convert(path)
    cid = ragstore.ensure_collection(collection)
    ext = external_id or path.stem
    metadata = {
        "title": path.stem,
        "source_uri": str(path),
        "source": "figmark",
        "language": converted.get("language"),
        "page_count": converted.get("page_count"),
    }
    job_id = ragstore.upsert(cid, ext, converted["markdown"], metadata)
    job = ragstore.wait_for_job(job_id)
    return {
        "external_id": ext,
        "collection_id": cid,
        "chunks": job.get("chunks"),
        "pages": converted.get("page_count"),
        "language": converted.get("language"),
        "markdown_chars": len(converted["markdown"]),
    }


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(
        description="Extract files with figmark and ingest the markdown into ragstore."
    )
    parser.add_argument("--collection", required=True, help="ragstore collection name")
    parser.add_argument("files", nargs="+", help="files to convert + ingest")
    args = parser.parse_args(argv)

    figmark = FigmarkClient()
    ragstore = RagstoreClient()
    for f in args.files:
        res = ingest_file(f, args.collection, figmark, ragstore)
        print(
            f"{f} -> {res['external_id']}: {res['chunks']} chunks, "
            f"{res['pages']} pages, lang={res['language']}, {res['markdown_chars']} md chars"
        )


if __name__ == "__main__":
    main()
