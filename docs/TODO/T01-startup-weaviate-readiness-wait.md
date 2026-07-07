# T01 — Cold-boot race: ragstore exits immediately when Weaviate is slow to come up

**Status:** PROMOTED → tracked as GitHub issue
[#8](https://github.com/Ztein/ragstore/issues/8) (the source of truth; it carries the
sharpened design + test strategy). This file is kept only as the original infra drop.
**Created:** 2026-07-07 (from infra ticket I-003 in macmini-cloudflare)

## Background

On the Mac Mini infra, ragstore and its Weaviate dependency run in **separate**
compose projects with no guaranteed start order. After a cold boot of the colima
VM (the 2026-07-07 incident) ragstore crash-looped at startup:

```
WeaviateConnectionError: Is Weaviate running and reachable at http://weaviate:8080?
→ Application startup failed. Exiting.
```

The lifespan connects Weaviate during startup (`src/ragstore/app.py:79`
`await weaviate.connect()` → `src/ragstore/weaviate_store.py:105 connect()`), so
if Weaviate isn't answering yet the process exits. With `restart: unless-stopped`
the container just loops — it restarts *as fast as* the dependency, not *after*
it becomes healthy — and never self-heals. It was recovered manually (wait for
Weaviate `healthy`, then restart ragstore, then doclib).

## Why this is subtle (respect the principles)

This is **not** a request to soften principle 2/3 (fail loud, no silent
fallbacks). A dependency that is *down* must still raise. The gap is that a
dependency that is *coming up* (present, reachable in a few seconds) is treated
identically to one that is broken. The fix is a **bounded startup readiness
wait**, not a fallback: retry the connect for a configurable timeout, then — if
Weaviate still isn't reachable — raise and exit exactly as today. No degraded
mode, no swallowed error.

## To do

1. **Bounded retry-with-backoff around the startup Weaviate connect.** In the
   lifespan/`build_service` path, retry `weaviate.connect()` (and readiness, e.g.
   `is_ready()`) with backoff up to a configurable timeout — suggest
   `WEAVIATE_STARTUP_TIMEOUT`, default ~60 s.
2. **Keep fail-loud after the timeout.** On timeout, raise the same
   `WeaviateConnectionError` and let startup fail — the readiness wait is a gate,
   not a fallback.
3. **Log the wait** ("waiting for Weaviate, attempt N…") so a slow boot is visible
   rather than a silent loop.
4. **Tests** for both paths (per the "test against real Weaviate" rule): Weaviate
   started late-but-within-timeout → ragstore starts OK; Weaviate never up →
   ragstore fails loud after the timeout.

## Done when

After a `colima stop && colima start` (cold boot), ragstore comes up green
**without** manual restart as long as Weaviate becomes reachable within the
timeout — and still fails loudly if Weaviate never answers. Verified with an
actual VM bounce.

## Related

- Infra ticket: `macmini-cloudflare/DOCS/tickets/I-003-cold-boot-dependency-race.md`
- Downstream sibling in doclib-mcp: `DOCS/TODO/T40.md` (doclib waits on ragstore
  the same way). The full chain is doclib → ragstore → weaviate; both hops need a
  readiness wait for the chain to survive a cold boot.
