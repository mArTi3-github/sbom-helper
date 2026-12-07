from __future__ import annotations

import importlib.metadata
import tomllib
from pathlib import Path

import pytest

from purl_resolver import version

REPO_ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(autouse=True)
def _clear_version_cache():
    version.get_app_version.cache_clear()
    yield
    version.get_app_version.cache_clear()


def _pyproject_version() -> str:
    with (REPO_ROOT / "pyproject.toml").open("rb") as fh:
        return tomllib.load(fh)["project"]["version"]


def test_app_version_matches_pyproject() -> None:
    assert version.get_app_version() == _pyproject_version()


def test_app_version_prefers_pyproject_over_installed_metadata(monkeypatch, tmp_path):
    fake = tmp_path / "pyproject.toml"
    fake.write_text('[project]\nversion = "9.9.9"\n')
    monkeypatch.setattr(version, "_PYPROJECT_PATH", fake)
    monkeypatch.setattr(importlib.metadata, "version", lambda name: "0.1.0")
    version.get_app_version.cache_clear()
    assert version.get_app_version() == "9.9.9"


def test_app_version_falls_back_to_metadata(monkeypatch, tmp_path):
    monkeypatch.setattr(version, "_PYPROJECT_PATH", tmp_path / "missing.toml")
    monkeypatch.setattr(importlib.metadata, "version", lambda name: "2.3.4")
    version.get_app_version.cache_clear()
    assert version.get_app_version() == "2.3.4"


def test_build_metadata_reads_environment(monkeypatch) -> None:
    monkeypatch.setenv("SBOM_GIT_SHA", "abc1234")
    monkeypatch.setenv("SBOM_BUILD_DATE", "2026-12-07T00:00:00Z")
    assert version.get_git_sha() == "abc1234"
    assert version.get_build_date() == "2026-12-07T00:00:00Z"


def test_build_metadata_empty_environment_is_none(monkeypatch) -> None:
    monkeypatch.setenv("SBOM_GIT_SHA", "")
    monkeypatch.delenv("SBOM_BUILD_DATE", raising=False)
    assert version.get_git_sha() is None
    assert version.get_build_date() is None


def test_build_info_shape(monkeypatch) -> None:
    monkeypatch.setenv("SBOM_GIT_SHA", "abc")
    monkeypatch.setenv("SBOM_BUILD_DATE", "2026-12-07T00:00:00Z")
    info = version.get_build_info()
    assert info == {
        "version": _pyproject_version(),
        "git_sha": "abc",
        "build_date": "2026-12-07T00:00:00Z",
    }
