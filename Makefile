IMAGE ?= ragstore:dev

.PHONY: install hooks test lint fmt up down build scan openapi eval release

install:
	uv sync --extra dev

hooks:
	git config core.hooksPath .githooks
	@echo "pre-push hook enabled (runs lint + format + full test suite locally)"

up:
	docker compose up -d weaviate

down:
	docker compose down

test: up
	uv run pytest

lint:
	uv run ruff check src tests tools eval
	uv run ruff format --check src tests tools eval

fmt:
	uv run ruff format src tests tools eval

build:
	docker build -t $(IMAGE) .

scan:
	trivy image --severity HIGH,CRITICAL --ignore-unfixed --exit-code 1 --scanners vuln \
		--ignorefile .trivyignore $(IMAGE)

# Export the OpenAPI schema to docs/openapi.json (no server / no network needed).
openapi:
	uv run python tools/export_openapi.py

# Run the figmark → ragstore RAG eval (needs FIGMARK_* + RAGSTORE_* env). Costs money.
eval:
	uv run python -m eval.run --collection figmark-eval

# Build, CVE-gate, then (optionally) push to GHCR and cut a GitHub release.
# Usage: make release VERSION=0.2.0  [PUSH=1]
release: build scan
	@test -n "$(VERSION)" || (echo "set VERSION=x.y.z" && exit 1)
	docker tag $(IMAGE) ghcr.io/ztein/ragstore:$(VERSION)
	docker tag $(IMAGE) ghcr.io/ztein/ragstore:latest
	@if [ "$(PUSH)" = "1" ]; then \
		docker push ghcr.io/ztein/ragstore:$(VERSION); \
		docker push ghcr.io/ztein/ragstore:latest; \
		gh release create v$(VERSION) --title "v$(VERSION)" --notes-from-tag || \
		gh release create v$(VERSION) --title "v$(VERSION)" --generate-notes; \
	else echo "built + tagged ghcr.io/ztein/ragstore:$(VERSION) (set PUSH=1 to publish)"; fi
