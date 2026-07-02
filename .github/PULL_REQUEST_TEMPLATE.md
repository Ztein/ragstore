## What & why

Briefly: what does this change and why.

## Checklist

- [ ] Test-first: a failing test was written, then the code (no mocks/fakes — real deps).
- [ ] `uv run pytest` passes locally (real Weaviate + SQLite + real provider).
- [ ] `ruff check` + `ruff format --check` clean.
- [ ] If the image changed: `make build && make scan` (Trivy 0 fixable HIGH/CRITICAL).
- [ ] `CHANGELOG.md` (Unreleased) and docs updated.
- [ ] API changes are additive under `/v1`, or a version bump + migration note is included.
