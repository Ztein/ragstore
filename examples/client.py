"""Minimal ragstore client (native /v1 API) using httpx.

    RAGSTORE_URL=http://localhost:8810 RAGSTORE_API_KEY=… uv run python examples/client.py
"""

from __future__ import annotations

import os
import time

import httpx

BASE = os.environ.get("RAGSTORE_URL", "http://localhost:8810").rstrip("/")
KEY = os.environ["RAGSTORE_API_KEY"]
H = {"Authorization": f"Bearer {KEY}"}


def main() -> None:
    with httpx.Client(base_url=BASE, headers=H, timeout=60) as c:
        cid = c.post("/v1/collections", json={"name": "demo"}).json()["id"]

        job = c.post(
            f"/v1/collections/{cid}/documents",
            json={
                "external_id": "doc-1",
                "content": "Employees get 25 days of paid vacation per year.",
                "metadata": {"title": "Leave policy", "source": "hr"},
                "version_token": "v1",
            },
        ).json()["job_id"]

        while c.get(f"/v1/jobs/{job}").json()["state"] not in ("done", "failed"):
            time.sleep(0.3)

        # Hybrid retrieval + optional generation with citations.
        result = c.post(
            "/v1/query",
            json={
                "collection_ids": [cid],
                "text": "How much vacation do employees get?",
                "k": 3,
                "mode": "hybrid",
                "generate": {"instructions": "Answer in one sentence."},
            },
        ).json()
        print("answer:", result["answer"])
        print("citations:", result["citations"])


if __name__ == "__main__":
    main()
