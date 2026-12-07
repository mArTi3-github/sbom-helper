from __future__ import annotations

import importlib.metadata
import os
import pathlib
import tomllib
from functools import lru_cache


def _resolve_pyproject_path(
    package_file: pathlib.Path, cwd: pathlib.Path
) -> pathlib.Path | None:
    candidates = (
        package_file.resolve().parents[2] / "pyproject.toml",
        cwd / "pyproject.toml",
    )
    for candidate in candidates:
        if candidate.is_file():
            return candidate
    return None


_PYPROJECT_PATH = _resolve_pyproject_path(pathlib.Path(__file__), pathlib.Path.cwd())


@lru_cache(maxsize=1)
def get_app_version() -> str:
    if _PYPROJECT_PATH is not None:
        try:
            with _PYPROJECT_PATH.open("rb") as handle:
                data = tomllib.load(handle)
            return data["project"]["version"]
        except (OSError, KeyError, tomllib.TOMLDecodeError):
            pass
    return importlib.metadata.version("sbom-helper")


def _env_or_none(name: str) -> str | None:
    value = os.environ.get(name, "").strip()
    return value or None


def get_git_sha() -> str | None:
    return _env_or_none("SBOM_GIT_SHA")


def get_build_date() -> str | None:
    return _env_or_none("SBOM_BUILD_DATE")


def get_build_info() -> dict[str, str | None]:
    return {
        "version": get_app_version(),
        "git_sha": get_git_sha(),
        "build_date": get_build_date(),
    }
