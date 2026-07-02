"""Export the ragstore OpenAPI schema to docs/openapi.json (no server, no network).

Builds the FastAPI app (which does not connect to any backend until its lifespan runs)
and dumps its OpenAPI document.
"""

from __future__ import annotations

import json
from pathlib import Path

from ragstore.app import create_app

OUT = Path(__file__).parent.parent / "docs" / "openapi.json"


def main() -> None:
    app = create_app()
    OUT.write_text(json.dumps(app.openapi(), indent=2) + "\n")
    print(f"wrote {OUT}")


if __name__ == "__main__":
    main()
