# Security Policy

## Reporting a vulnerability

Please report security issues privately via a
[GitHub security advisory](https://github.com/Ztein/ragstore/security/advisories/new)
rather than a public issue. We aim to acknowledge within a few days.

## Security posture

- **Hardened image.** The built image must pass Trivy with **zero fixable HIGH/CRITICAL
  CVEs**: `trivy image --severity HIGH,CRITICAL --ignore-unfixed --exit-code 1`
  (`make scan`). Multi-stage build, non-root user, pinned base.
- **No ML models / no heavy runtimes in the image.** Embeddings and generation are external
  OpenAI-compatible HTTP endpoints called with `httpx` — no torch/transformers/litellm.
- **Auth.** All endpoints except `/health`, `/ready`, `/version` require a Bearer token
  (`Authorization: Bearer <key>` or `X-API-Key`), compared in constant time.
- **Secrets** are provided at runtime via env — never baked into the image or committed.
- **Fail loud.** Misconfiguration raises at startup; failed ingestion jobs are recorded
  as `failed` with the error — never a silent partial success.

## Supported versions

The latest minor release receives security fixes.
