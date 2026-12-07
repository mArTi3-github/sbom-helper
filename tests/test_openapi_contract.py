from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "scripts"))

from generate_openapi import render_openapi  # noqa: E402


def test_openapi_snapshot_is_current() -> None:
    snapshot = ROOT / "specs" / "contracts" / "openapi.json"
    assert snapshot.is_file(), "run scripts/generate_openapi.py"
    assert snapshot.read_text(encoding="utf-8") == render_openapi()
