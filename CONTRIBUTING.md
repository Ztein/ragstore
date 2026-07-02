# Contributing to ragstore

Thanks for your interest! ragstore is a small, principled codebase — please keep changes
aligned with the engineering principles below.

## Principles (non-negotiable)

1. **Strict TDD.** Write the failing test first, then the code.
2. **Fail loudly.** Clear errors; never hide a failure or fake a success.
3. **Minimal / no fallbacks.** Misconfiguration or a down dependency raises.
4. **Never mock or fake — test against the real source.** Tests run against a **real
   Weaviate**, a **real SQLite file**, and the **real** embedding/LLM provider. There are
   no stub servers. Provider-dependent tests skip (with a clear reason) only when
   credentials are absent — they are never replaced by a fake.
5. **Hardened image.** Keep the image Trivy-clean (`make scan`) and free of heavy runtimes.

## Local setup

```bash
docker compose up -d weaviate      # real Weaviate dependency
cp .env.example .env               # fill in real EMBEDDING_*/LLM_* credentials
uv sync --extra dev
make hooks                         # enable the pre-push hook (lint + format + tests)
uv run pytest                      # full suite (real Weaviate + SQLite + real provider)
```

## Tests run locally, not in CI

There is **no GitHub Actions** — tests need a real Weaviate and a real provider, and we keep
provider credentials off GitHub. The `pre-push` hook runs `ruff check`, `ruff format
--check`, and the full `pytest` suite before every push. Image build + CVE gate:
`make build && make scan`.

## Pull requests

- Branch from `main`; keep PRs focused.
- New behavior needs a test. Match the surrounding style (ruff, 100-col).
- Update `CHANGELOG.md` (Unreleased) and any relevant docs.
- The API is versioned: additive changes go under `/v1`; breaking changes need a version bump
  and a migration note.

## Releasing (maintainers)

`make build && make scan` → tag → `make release` (build, Trivy gate, optional GHCR push,
`gh release`). See the `Makefile`.
