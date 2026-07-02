"""RAG eval harness: ingest the figmark corpus into ragstore and measure retrieval.

Real end to end (no fakes): converts real files with figmark, ingests into a real ragstore,
runs probe queries, and writes a recall@k + latency report to docs/eval.md.

    FIGMARK_URL=… FIGMARK_TOKEN=… RAGSTORE_URL=… RAGSTORE_API_KEY=… \
      uv run python -m eval.run --collection figmark-eval [--k 5] [--full]

By default it samples a few PDFs from figmark's `testfiler/`; `--full` uses
`examples/eval/` (large). Costs money (figmark runs a vision LLM per figure).
"""

from __future__ import annotations

import argparse
import json
import time
from pathlib import Path

import httpx

from tools.figmark_ingest import FigmarkClient, RagstoreClient, ingest_file

FIGMARK_ROOT = Path("/Users/joelstenberg/Documents/pdf_parser")
QUERIES = Path(__file__).parent / "queries.json"
REPORT = Path(__file__).parent.parent / "docs" / "eval.md"


def _corpus(full: bool) -> list[Path]:
    root = FIGMARK_ROOT / ("examples/eval" if full else "testfiler")
    if not root.is_dir():
        raise SystemExit(f"corpus dir not found: {root}")
    files = sorted(p for p in root.rglob("*.pdf"))
    if not files:
        raise SystemExit(f"no PDFs under {root}")
    return files if full else files[:3]


def _query(rag: RagstoreClient, cid: str, text: str, k: int, mode: str) -> tuple[list[str], float]:
    t0 = time.monotonic()
    resp = httpx.post(
        f"{rag.base_url}/v1/query",
        headers={"Authorization": f"Bearer {rag.api_key}"},
        json={"collection_ids": [cid], "text": text, "k": k, "mode": mode},
        timeout=60,
    )
    resp.raise_for_status()
    dt = (time.monotonic() - t0) * 1000
    ids = [c["document_external_id"] for c in resp.json()["chunks"]]
    return ids, dt


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--collection", default="figmark-eval")
    ap.add_argument("--k", type=int, default=5)
    ap.add_argument("--full", action="store_true")
    args = ap.parse_args(argv)

    figmark, rag = FigmarkClient(), RagstoreClient()
    queries = json.loads(QUERIES.read_text())["queries"]

    print("Ingesting corpus via figmark…")
    for f in _corpus(args.full):
        res = ingest_file(f, args.collection, figmark, rag)
        print(f"  {res['external_id']}: {res['chunks']} chunks ({res['pages']} pages)")
    cid = rag.ensure_collection(args.collection)

    rows, hits, lat = [], 0, []
    for q in queries:
        for mode in ("semantic", "keyword", "hybrid"):
            ids, dt = _query(rag, cid, q["text"], args.k, mode)
            hit = q["expect"] in ids
            if mode == "hybrid":
                hits += int(hit)
                lat.append(dt)
            rows.append((q["text"], mode, "✅" if hit else "❌", f"{dt:.0f} ms"))

    recall = hits / len(queries) if queries else 0.0
    avg_lat = sum(lat) / len(lat) if lat else 0.0
    lines = [
        "# Eval results",
        "",
        f"Corpus: {'examples/eval' if args.full else 'testfiler (sample)'} via figmark. "
        f"k={args.k}. Real figmark + real ragstore + real provider (no fakes).",
        "",
        f"**hybrid recall@{args.k}: {recall:.0%}** · avg query latency: {avg_lat:.0f} ms",
        "",
        "| query | mode | hit | latency |",
        "|---|---|---|---|",
        *[f"| {text} | {mode} | {hit} | {ms} |" for text, mode, hit, ms in rows],
    ]
    REPORT.write_text("\n".join(lines) + "\n")
    print(f"\nhybrid recall@{args.k}={recall:.0%}, avg latency={avg_lat:.0f}ms → {REPORT}")


if __name__ == "__main__":
    main()
