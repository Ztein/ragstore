# Spec — Source Sync Connector (point-at-a-node → keep ragstore in sync)

**Status:** Draft for review · **Date:** 2026-07-07 · **Owner repo:** TBD (see §3)

## 1. Intent

Give ragstore a *primary* ingestion path that isn't "POST one document at a time":
**point at a source node** (typically a SharePoint folder/drive subtree), ingest **every
file under it** — with **permissions and metadata** — and then **keep the index synced**
with the source as files are added, changed, moved, deleted, or re-permissioned.

## 2. Scope & non-goals

**In scope:** enumerating a source subtree; extracting file content to text/markdown;
upserting into ragstore with stable identity, `version_token`, metadata and ACL; detecting
and applying deletes; keeping permissions fresh; running continuously (scheduled/triggered);
durable per-source state and observability.

**Non-goals / boundaries:**
- **Not in ragstore core.** ragstore must not grow SharePoint/WebDAV/Graph dependencies or
  auth flows — source access stays in the connector. Note: extraction now lives in
  ragstore (file-in), but as a **delegated external provider** (figmark), not bundled
  loaders — see ADR [0002](../decisions/0002-file-in-ragstore-external-extraction.md). The
  connector therefore streams **raw files** to ragstore and never extracts.
- **Not in doclib.** doclib is just *one* of many possible consumers; the connector is a
  shared mechanism, not a doclib feature.
- Not a general ETL platform. One job: converge a source subtree into a ragstore
  collection, correctly and repeatedly.

## 3. Placement decision (the core question)

**Recommendation: a separate, standalone component with its own image** (a *client* of
ragstore and of figmark), not code inside the ragstore retrieval service.

Why separate:
1. **Preserves ragstore's charter** — source-agnostic, hardened, minimal retrieval image
   (no ML/heavy runtimes, Trivy-clean). Connectors pull in source SDKs, WebDAV/Graph
   clients, OAuth/cert flows, webhook receivers — none of which belong in the retrieval
   runtime.
2. **Reusable by every consumer.** ragstore = shared *retrieval* backend; the connector =
   shared *ingestion/sync* backend. Consumers (doclib, others) orchestrate/use them but
   don't re-implement sync.
3. **Independent scaling & blast radius.** A crawl storm or a flaky source can't degrade
   retrieval latency; the connector restarts without touching the index service.

Repo location is a smaller, reversible choice: a co-located module in this repo (separate
deployable/image) is fine to start; split to its own repo later if it grows. The **process
boundary** (own image, talks to ragstore over HTTP) is the part that matters and should not
be compromised.

## 4. Mental model: a reconciler, not an importer

Treat it as **desired-state reconciliation** (like Kubernetes/Terraform), not a one-shot
import:

- **Source subtree = desired state.** **ragstore collection = observed state.**
- The connector **continuously converges** observed → desired. Running it twice is a no-op
  the second time (idempotent), so it is **restartable and self-healing**: a full reconcile
  can always be run and re-embeds nothing that hasn't changed.

This is possible *today* because ragstore already exposes the needed primitives:

| Primitive (ragstore) | Role in the reconcile loop |
|---|---|
| `POST /v1/collections/{id}/documents` (upsert w/ `version_token`) | Apply desired state; **skip-if-unchanged** makes re-runs cheap |
| `GET /v1/collections/{id}/documents` → `external_id, version_token, metadata` | The **observed-state view** to diff against the source |
| `DELETE …/documents/{external_id}` and `…/delete-by-filter` | Remove files deleted (or moved out) at the source |
| `metadata` + `acl_principals` + `classification` + query-time `principal` trimming | Carry source permissions into retrieval |
| async job queue | Durable indexing of each upsert |

## 5. Architecture

```
            ┌──────────────── Sync Connector (new component) ─────────────────┐
 Source ──► │  SourceConnector (adapter)   Reconciler        State store       │ ──► ragstore
 (SP/WebDAV)│  enumerate + delta           diff desired vs   per-source         │   file-in /v1 API
            │  fetch RAW bytes/meta/ACL    observed → apply  cursor+status      │   (extract→chunk→embed;
            │  Scheduler / webhook ── triggers a sync run                       │    figmark server-side)
            └─────────────────────────────────────────────────────────────────┘
```

Extraction is **not** in the connector — ragstore is file-in and delegates extraction to
figmark server-side (ADR [0002](../decisions/0002-file-in-ragstore-external-extraction.md)).
The connector streams raw files.

- **SourceConnector** — the pluggable adapter (Nextcloud/WebDAV first, SharePoint/Graph
  later) behind one interface (§6). All source-specific code lives here.
- **Reconciler** — source-agnostic diff+apply loop (§7). Talks only to the SourceConnector
  interface and ragstore's HTTP API.
- **State store** — durable per-source `delta cursor` + per-file `sync status`/retries
  (small SQLite, mirroring ragstore's own choice). Fail loud.
- **Scheduler / trigger** — periodic full reconcile + optional delta pulls + optional
  webhook receiver (§10).

## 6. The `SourceConnector` interface

One adapter per source type. Everything source-specific is behind this seam.

```python
class SourceItem:
    id: str                 # source's IMMUTABLE item id (e.g. Graph driveItem id)
    path: str               # human path under the node (metadata only, NOT identity)
    name: str
    change_token: str       # source change marker: ETag/cTag/quickXorHash
    acl_fingerprint: str    # stable hash of the effective permissions (see §9)
    is_deleted: bool        # tombstone (delta feeds surface deletes this way)
    mime: str
    size: int

class SourceConnector(Protocol):
    async def list(self, node: str, cursor: str | None) -> tuple[list[SourceItem], str]:
        """Enumerate items under `node`. With a cursor, return only changes since it
        (delta); return the next cursor. Without, a full listing + an initial cursor."""

    async def fetch_content(self, item: SourceItem) -> bytes: ...

    async def resolve_principals(self, item: SourceItem) -> list[str]:
        """Effective ACL as a flat list of principals (users/groups) for this item."""
```

## 7. The sync loop (reconciler)

```
run_sync(source, node, collection):
    items, next_cursor = source.list(node, state.cursor(source))     # delta if we have one
    seen = set()

    for item in items:
        seen.add(item.id)
        if item.is_deleted:
            ragstore.delete(collection, external_id=item.id); continue

        token = version_token(item)                 # §8 — content + ACL fingerprint
        if state.token(item.id) == token: continue  # local fast-path skip (optional)

        raw   = source.fetch_content(item)                       # RAW bytes — no extraction here
        principals = source.resolve_principals(item)
        ragstore.upload_file(collection,             # multipart file-in; ragstore extracts
            external_id = item.id,                   # STABLE id, not path (§8)
            file        = raw,
            filename    = item.name,                 # + content-type: ragstore picks the extractor
            mime        = item.mime,
            version_token = token,                   # ragstore also skips if unchanged
            metadata    = {path, name, title, source_uri, classification, ...},
            acl_principals = principals)
        state.record(item.id, token)

    # Deletes / reconciliation (only on a FULL pass, not a delta pass):
    if full_pass:
        observed = ragstore.list_documents(collection)            # external_id + version_token
        for ext in {d.external_id for d in observed} - seen:
            ragstore.delete(collection, ext)                      # gone at the source

    state.set_cursor(source, next_cursor)
```

Two passes matter: **delta passes** (cheap, frequent, apply changes incl. tombstones) and a
**periodic full pass** (authoritative; catches missed deletes/events). `version_token`
skip-if-unchanged keeps the full pass cheap.

## 8. Identity & idempotency

- **`external_id` = the source's immutable item id** (e.g. Graph `driveItem.id`), never the
  path. Moves/renames then update in place instead of duplicating.
- **`version_token` = `hash(content_change_token + acl_fingerprint)`.** This is the crucial
  subtlety: if only permissions change, the *content* ETag is unchanged, so a content-only
  token would let ragstore skip and leave **stale ACL**. Folding the ACL fingerprint into
  the token forces a re-sync when permissions change. (Alternative: a separate periodic
  ACL-refresh pass; folding it in is simpler and correct.)

## 9. Permissions / ACL

- The connector resolves **effective principals** per item (SharePoint inheritance, unique
  per-item perms, group expansion) and stores them as ragstore `acl_principals`;
  query-time `principal` trimming enforces access.
- `acl_fingerprint` is a stable hash of that resolved set, used in the version token (§8) so
  permission changes trigger re-sync even when content is identical.
- Decision to make: **how deep to expand groups** (store group principals and expand at
  query time, vs. expand to users at ingest). Group principals + query-time expansion keeps
  the index stable when membership changes, at the cost of a membership lookup on query.

## 10. Sync triggers

Recommended hybrid, in build order:
1. **Periodic full reconcile** — the robust baseline; authoritative for deletes. Cheap via
   skip-if-unchanged.
2. **Delta pulls** — SharePoint/Graph `delta` queries (and WebDAV ETag/PROPFIND) applied on
   a short schedule for freshness; deletes arrive as tombstones.
3. **Webhooks** (Graph change subscriptions) — optional, lowest latency; always backed by
   the periodic full reconcile as a safety net for missed events.

## 11. State, durability, observability (fail loud)

- Per-source **delta cursor**; per-file **status** (`ok|failed|pending`) + `last_token` +
  retry count; **last successful sync** timestamp.
- Every failed file recorded with its error (mirrors ragstore's failed-job convention) —
  never a silent skip. A source outage raises; it does not degrade to "partial success"
  presented as success.
- Metrics: files scanned / upserted / skipped / deleted / failed per run; sync lag.

## 12. Does ragstore need changes?

**Yes — the file-in work is a prerequisite** (ADR
[0002](../decisions/0002-file-in-ragstore-external-extraction.md)): a batch multipart
file-ingestion endpoint + an extractor registry (passthrough for text/markdown, figmark for
the rest). The connector depends on that endpoint. The reconciliation primitives it also
needs (`version_token` skip, `list_documents`, `delete`/`delete-by-filter`) already exist.

Possible later primitives (only if scale demands):
- A cheap **reconciliation manifest** endpoint (`external_id`+`version_token` only, streamed)
  so a full pass over large collections doesn't page full metadata.
- An optional **sync-run token** to scope deletes atomically to one crawl.
These are additive to ragstore and don't compromise its source-agnostic core.

## 13. Incremental delivery (proposed tickets)

0. **Prerequisite — ragstore file-in** (ADR
   [0002](../decisions/0002-file-in-ragstore-external-extraction.md)): batch multipart
   file-ingestion endpoint + extractor registry (passthrough + figmark). The connector's
   ticket 1 depends on this.
1. **Skeleton + reconciler** against a fake-free real source: `SourceConnector` for
   **Nextcloud/WebDAV** (the existing SharePoint stand-in with real ACL), full-pass
   reconcile only, no deltas. Prove: enumerate → fetch raw file → **upload to ragstore**
   (which extracts) w/ token+ACL → delete-missing → principal-trimmed retrieval. (Tests
   against real Nextcloud + real ragstore, per the no-fakes rule.)
2. **Identity + version_token w/ ACL fingerprint**; permission-only change triggers re-sync.
3. **Delta pulls + tombstone deletes**; per-source cursor state.
4. **SharePoint/Graph connector** behind the same interface (auth, `delta`, driveItem ids).
5. **Webhooks** + periodic full-reconcile safety net.
6. **Observability**: per-run metrics + failed-file surfacing; wire into the ztein-infra
   registry as its own service.

## 14. Open decisions

- **Repo home:** co-located module in this repo (separate image) vs. its own repo.
- **Group ACL:** store+expand groups at query time vs. expand to users at ingest.
- **Version token source per connector:** Graph `cTag`/`quickXorHash` vs. WebDAV ETag —
  confirm each is stable across non-content changes.
- **Collection mapping:** one collection per source node vs. one shared collection with a
  `source`/`node` metadata filter (ragstore filters already support the latter).
