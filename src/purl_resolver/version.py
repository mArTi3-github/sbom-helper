from __future__ import annotations

import importlib.metadata
import os
import pathlib
import tomllib
from functools import lru_cache

_PYPROJECT_PATH = pathlib.Path(__file__).resolve().parents[2] / "pyproject.toml"


@lru_cache(maxsize=1)
def get_app_version() -> str:
    try:
        with _PYPROJECT_PATH.open("rb") as handle:
            data = tomllib.load(handle)
        return data["project"]["version"]
    except (OSError, KeyError, tomllib.TOMLDecodeError):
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
