# ADR 0002 — File-in ragstore with an external extraction provider

- **Status:** Accepted
- **Date:** 2026-07-07
- **Supersedes:** the "text-in only" stance in ADR [0001](0001-build-vs-adopt-rag_api.md)
  and `docs/architecture.md` ("Source crawling, file conversion … is figmark's / the
  consumer's job"), and the rag_api-compat `415 (binary)` / `501 (/text)` behaviour in
  `docs/migration-from-rag_api.md`.

## Context

ragstore's ingestion was **text-in**: callers had to extract documents to text/markdown
themselves (via figmark) and POST the text. The mature comparable,
[danny-avila/rag_api](https://github.com/danny-avila/rag_api), is instead **file-in**: its
`POST /embed` takes a multipart `UploadFile` and extracts internally using LangChain
community loaders selected by extension/MIME (`get_loader`: `SafePyPDFLoader`,
`Docx2txtLoader`, `Unstructured*Loader`, `CSVLoader`, `TextLoader`). There is no raw-text
ingestion endpoint — you hand it a file.

We want the same **"hand ragstore a file (or files)"** ergonomics so that the upcoming sync
connector (and any consumer) does not have to own extraction. But rag_api runs those loaders
**in-process**, pulling in `pypdf`, `unstructured`, `python-docx`, `openpyxl`, etc. — exactly
the heavy dependencies ragstore's hardened, Trivy-clean, no-ML-runtime image exists to avoid.

## Decision

**ragstore accepts files and owns the extract → chunk → embed → index pipeline, but delegates
extraction to an external provider — it does not bundle document loaders in its image.**

This mirrors how ragstore already treats embeddings and generation: external,
OpenAI-compatible HTTP endpoints configured via env. Extraction becomes a third external
provider category.

- **Extractor registry keyed by MIME/type** (the same pattern as the chunking-strategy
  registry): pick the right extractor per file.
  - **Pure text formats → built-in passthrough** (`text/plain`, `text/markdown`). No network
    call, no dependency.
  - **Everything else → the external extraction provider (figmark)** over HTTP
    (`EXTRACTION_BASE_URL` / `EXTRACTION_API_KEY`), which returns RAG-friendly markdown.
- **Fail loud** on a type neither passthrough nor the provider can handle — figmark already
  returns a clear "Supported formats: …" error; ragstore surfaces it (no silent skip, no
  degraded mode).
- A **batch file-ingestion endpoint** accepts one or more files (multipart); each file
  becomes a document. Callers still supply `external_id`, `version_token`, `metadata` and
  `acl_principals` (unchanged reconciliation/ACL contract).

## Why this over the alternatives

- **vs. bundling loaders (the rag_api way):** keeps the retrieval image minimal and
  Trivy-clean; extraction deps/CVEs live in figmark, not ragstore.
- **vs. staying text-in (status quo):** every consumer had to re-implement the
  extract-then-post dance; file-in removes that and lets ragstore pick the chunking strategy
  from the *real* extracted structure (feeds the `auto`/`fits()` selection from #4).
- **Bonus quality:** figmark produces better RAG markdown than pypdf/unstructured — vision
  figure descriptions, table reconstruction, OCR — so extraction quality goes up, not just
  image hygiene.

figmark already covers the rich formats (verified 2026-07-07): `pdf, epub, docx, xlsx, pptx`
(LibreOffice in-image), csv/ods, and images (OCR). So the passthrough set is genuinely just
pure text.

## Consequences

- ragstore gains an **extraction provider dependency** for non-text files (figmark, or any
  compatible extractor). It is optional at startup and enforced only when a non-text file is
  ingested (same "required only when used" pattern as the generation LLM). Ingesting only
  text/markdown needs no provider.
- The rag_api-compat root `/embed` can accept binaries (drop the 415); `/text` extraction can
  be implemented (drop the 501) by delegating to the provider. `docs/migration-from-rag_api.md`
  and `docs/architecture.md` must be updated to reflect file-in.
- The **sync connector no longer extracts** — it streams raw files to ragstore. The connector
  spec's Extractor box moves into ragstore (see `docs/design/sync-connector-spec.md`).
- Principle check: still **fail loud, no fallbacks, no bundled ML/heavy runtimes, no fakes**.
  The extractor registry is a routing table, not a fallback chain.

## Ragstore-side delivery (ticket breakdown)

1. **Extractor abstraction + registry + passthrough.** An `Extractor` protocol
   (`extract(bytes, mime, filename) -> markdown`) + a MIME-keyed registry (mirrors
   `chunking/base.py`). Built-in passthrough for `text/plain` + `text/markdown`. Unknown/
   unroutable type → fail loud. Unit tests.
2. **Figmark extraction provider.** An external-HTTP extractor (`EXTRACTION_BASE_URL` /
   `EXTRACTION_API_KEY` in `config.py`, fail-loud/optional-until-used) that POSTs to figmark's
   `/v1/convert` and returns markdown. Registered for the non-text MIME types. Tested against
   the **real** figmark (skip if unset, per the no-fakes rule).
3. **Batch file-ingestion endpoint.** `POST /v1/collections/{id}/documents:upload` (or extend
   the existing documents endpoint) — multipart, **one or more files**; per-file
   `external_id` / `version_token` / `metadata` / `acl_principals`; MIME sniff (content-type
   + filename) → extractor selection. Enqueues the same async ingestion jobs.
4. **Pipeline wiring.** `extract → select_chunker (auto) → embed → index`; the chosen
   extractor recorded per document/chunk (observability), alongside the chunk strategy.
5. **rag_api-compat + docs.** Root `/embed` accepts binaries (delegates to the provider; drop
   415); optionally implement `/text` (drop 501). Update `docs/architecture.md`,
   `docs/migration-from-rag_api.md`, `docs/configuration.md` (`EXTRACTION_*`), and `.env.example`.

## Open items

- **Extractor selection granularity:** by MIME only, or MIME + extension fallback when the
  content-type is generic (`application/octet-stream`)? Lean on figmark's own sniffing as the
  backstop.
- **Provider contract:** wrap figmark's native `/v1/convert` directly, or define a thin
  provider interface so a different extractor can be swapped in (as with embeddings/LLM)?
  Recommend a minimal `ExtractionClient` seam.
