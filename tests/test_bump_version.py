from __future__ import annotations

import json
import shutil
import subprocess
import tomllib
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPT = REPO_ROOT / "scripts" / "bump-version.sh"


def _make_project(tmp_path: Path) -> Path:
    (tmp_path / "frontend").mkdir()
    (tmp_path / "scripts").mkdir()
    (tmp_path / "pyproject.toml").write_text('[project]\nname = "x"\nversion = "1.2.3"\n')
    (tmp_path / "frontend" / "package.json").write_text('{\n  "version": "1.2.3"\n}\n')
    shutil.copy2(SCRIPT, tmp_path / "scripts" / "bump-version.sh")
    return tmp_path


def _versions(root: Path) -> tuple[str, str]:
    py = tomllib.loads((root / "pyproject.toml").read_text())["project"]["version"]
    js = json.loads((root / "frontend" / "package.json").read_text())["version"]
    return py, js


def _run(root: Path, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["bash", "scripts/bump-version.sh", *args],
        cwd=root,
        text=True,
        capture_output=True,
    )


def test_patch_bump(tmp_path: Path) -> None:
    root = _make_project(tmp_path)
    result = _run(root, "patch")
    assert result.returncode == 0, result.stderr
    assert _versions(root) == ("1.2.4", "1.2.4")


def test_minor_bump(tmp_path: Path) -> None:
    root = _make_project(tmp_path)
    result = _run(root, "minor")
    assert result.returncode == 0, result.stderr
    assert _versions(root) == ("1.3.0", "1.3.0")


def test_major_bump(tmp_path: Path) -> None:
    root = _make_project(tmp_path)
    result = _run(root, "major")
    assert result.returncode == 0, result.stderr
    assert _versions(root) == ("2.0.0", "2.0.0")


def test_invalid_argument_fails_without_change(tmp_path: Path) -> None:
    root = _make_project(tmp_path)
    result = _run(root, "banana")
    assert result.returncode != 0
    assert _versions(root) == ("1.2.3", "1.2.3")


def test_non_semver_current_version_fails(tmp_path: Path) -> None:
    root = _make_project(tmp_path)
    (root / "pyproject.toml").write_text('[project]\nversion = "dev"\n')
    result = _run(root, "patch")
    assert result.returncode != 0
    assert _versions(root) == ("dev", "1.2.3")


def test_missing_frontend_package_json_is_skipped(tmp_path: Path) -> None:
    root = _make_project(tmp_path)
    (root / "frontend" / "package.json").unlink()
    result = _run(root, "patch")
    assert result.returncode == 0, result.stderr
    py = tomllib.loads((root / "pyproject.toml").read_text())["project"]["version"]
    assert py == "1.2.4"
