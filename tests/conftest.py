from __future__ import annotations

import os

import pytest

from purl_resolver.resolver.interface import Resolution
from tests.helpers import FakeResolver


def pytest_addoption(parser: pytest.Parser) -> None:
    parser.addoption(
        "--run-e2e",
        action="store_true",
        default=False,
        help="Run e2e tests that require external network or Docker",
    )


def _e2e_enabled(config: pytest.Config) -> bool:
    return config.getoption("--run-e2e") or os.environ.get("RUN_E2E") == "1"


def pytest_collection_modifyitems(
    config: pytest.Config, items: list[pytest.Item]
) -> None:
    if _e2e_enabled(config):
        return
    skip_e2e = pytest.mark.skip(
        reason="e2e test; pass --run-e2e or set RUN_E2E=1 to run"
    )
    for item in items:
        if "e2e" in item.keywords:
            item.add_marker(skip_e2e)


@pytest.fixture
def fake_resolvers() -> list[FakeResolver]:
    return [
        FakeResolver(
            resolution=Resolution(
                purl="pkg:pypi/requests@2.31.0",
                repository_url="https://github.com/psf/requests",
            ),
        ),
    ]


@pytest.fixture
def fake_empty_resolvers() -> list[FakeResolver]:
    return [FakeResolver()]
