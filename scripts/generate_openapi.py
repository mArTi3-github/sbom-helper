#!/usr/bin/env python3
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from purl_resolver.main import app  # noqa: E402


def render_openapi() -> str:
    return json.dumps(
        app.openapi(),
        indent=2,
        ensure_ascii=False,
        sort_keys=True,
    ) + "\n"


def main() -> None:
    output = ROOT / "specs" / "contracts" / "openapi.json"
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(render_openapi(), encoding="utf-8")
    print(f"Wrote {output}")


if __name__ == "__main__":
    main()
