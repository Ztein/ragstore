# Quickstart (curl)

Assumes ragstore on `http://localhost:8810` and `KEY=$RAGSTORE_API_KEY`.

## Native API (`/v1`)

```bash
# create a collection
CID=$(curl -s -XPOST localhost:8810/v1/collections -H "Authorization: Bearer $KEY" \
  -H 'Content-Type: application/json' -d '{"name":"demo"}' | jq -r .id)

# ingest text (async → job_id)
JOB=$(curl -s -XPOST localhost:8810/v1/collections/$CID/documents -H "Authorization: Bearer $KEY" \
  -H 'Content-Type: application/json' \
  -d '{"external_id":"d1","content":"Employees get 25 vacation days.","version_token":"v1"}' | jq -r .job_id)

# poll the job
curl -s localhost:8810/v1/jobs/$JOB -H "Authorization: Bearer $KEY"

# hybrid query (+ optional generation)
curl -s -XPOST localhost:8810/v1/query -H "Authorization: Bearer $KEY" \
  -H 'Content-Type: application/json' \
  -d "{\"collection_ids\":[\"$CID\"],\"text\":\"vacation days\",\"k\":3,\"mode\":\"hybrid\"}"
```

## rag_api-compatible API (root)

```bash
# upload already-extracted text/markdown (entity_id ~ collection, file_id ~ document)
curl -s -XPOST localhost:8810/embed -H "Authorization: Bearer $KEY" \
  -F file_id=d1 -F entity_id=demo -F 'file=@notes.md;type=text/markdown'

# query one file
curl -s -XPOST localhost:8810/query -H "Authorization: Bearer $KEY" \
  -H 'Content-Type: application/json' \
  -d '{"query":"vacation days","file_id":"d1","k":3,"entity_id":"demo"}'
```

For PDFs/Office docs, extract with figmark first — see
[../docs/migration-from-rag_api.md](../docs/migration-from-rag_api.md).
