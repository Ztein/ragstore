"""Tests for the figmark→ragstore ingestion tool.

Fail-loud config checks always run (no network). The real roundtrip runs only when
figmark AND a ragstore endpoint are configured (FIGMARK_URL/FIGMARK_TOKEN/RAGSTORE_URL) —
it hits the real figmark + real ragstore (no fakes) and is skipped otherwise.
"""

import os

import pytest

from tools.figmark_ingest import (
    FigmarkClient,
    FigmarkError,
    RagstoreClient,
    RagstoreError,
    ingest_file,
)

requires_figmark_ingest = pytest.mark.skipif(
    not (
        os.environ.get("FIGMARK_URL")
        and os.environ.get("FIGMARK_TOKEN")
        and os.environ.get("RAGSTORE_URL")
    ),
    reason="set FIGMARK_URL/FIGMARK_TOKEN/RAGSTORE_URL to run the real figmark ingest roundtrip",
)


def test_figmark_client_requires_url(monkeypatch):
    monkeypatch.delenv("FIGMARK_URL", raising=False)
    monkeypatch.delenv("FIGMARK_TOKEN", raising=False)
    with pytest.raises(FigmarkError, match="FIGMARK_URL"):
        FigmarkClient()


def test_figmark_client_requires_token(monkeypatch):
    monkeypatch.setenv("FIGMARK_URL", "https://figmark.example")
    monkeypatch.delenv("FIGMARK_TOKEN", raising=False)
    with pytest.raises(FigmarkError, match="FIGMARK_TOKEN"):
        FigmarkClient()


def test_ragstore_client_requires_url(monkeypatch):
    monkeypatch.delenv("RAGSTORE_URL", raising=False)
    with pytest.raises(RagstoreError, match="RAGSTORE_URL"):
        RagstoreClient()


def test_convert_missing_file_fails_loud():
    fm = FigmarkClient(base_url="https://figmark.example", token="t")
    with pytest.raises(FigmarkError, match="file not found"):
        fm.convert("/no/such/file.pdf")


def _smallest_testfile() -> str | None:
    root = "/Users/joelstenberg/Documents/pdf_parser/testfiler"
    if not os.path.isdir(root):
        return None
    pdfs = [os.path.join(root, f) for f in os.listdir(root) if f.lower().endswith(".pdf")]
    return min(pdfs, key=os.path.getsize) if pdfs else None


@requires_figmark_ingest
def test_ingest_roundtrip_real():
    path = _smallest_testfile()
    if path is None:
        pytest.skip("no figmark testfiler PDFs available")
    figmark = FigmarkClient()
    if not figmark.ready():
        pytest.skip("figmark not reachable")
    result = ingest_file(path, "figmark-eval", figmark=figmark, ragstore=RagstoreClient())
    assert result["chunks"] and result["chunks"] >= 1
    assert result["markdown_chars"] > 0
