#!/usr/bin/env python3
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "scripts"))

from generate_openapi import render_openapi  # noqa: E402


def main() -> int:
    snapshot = ROOT / "specs" / "contracts" / "openapi.json"
    if not snapshot.is_file():
        print(
            f"Missing {snapshot}; run scripts/generate_openapi.py",
            file=sys.stderr,
        )
        return 1

    if snapshot.read_text(encoding="utf-8") != render_openapi():
        print(
            "OpenAPI snapshot is stale; run scripts/generate_openapi.py",
            file=sys.stderr,
        )
        return 1

    print("OpenAPI snapshot is up to date")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
