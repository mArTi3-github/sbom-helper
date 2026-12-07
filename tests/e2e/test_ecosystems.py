from __future__ import annotations

import httpx
import pytest

from purl_resolver.resolver.ecosystems import _API_URL, EcosystemsResolver
from purl_resolver.resolver.interface import Resolution
from purl_resolver.resolver.retry import RetryConfig

pytestmark = pytest.mark.e2e

_TRANSIENT_WARNING_PREFIXES = (
    "ecosyste.ms timeout",
    "ecosyste.ms network error",
    "ecosyste.ms error",
)


def _skip_if_unavailable(result: Resolution) -> None:
    for warning in result.warnings:
        if warning.startswith(_TRANSIENT_WARNING_PREFIXES):
            pytest.skip(f"ecosyste.ms unavailable, skipping e2e: {warning}")


@pytest.fixture(scope="module", autouse=True)
def _require_network() -> None:
    try:
        response = httpx.get(
            _API_URL,
            params={"purl": "pkg:pypi/requests"},
            timeout=10.0,
            headers={"User-Agent": "sbom-helper-tests/0.1.0"},
        )
    except httpx.HTTPError as exc:
        pytest.skip(f"ecosyste.ms unreachable, skipping e2e: {exc}")
    if response.status_code != 200:
        pytest.skip(
            f"ecosyste.ms unavailable (HTTP {response.status_code}), skipping e2e"
        )


def _resolver() -> EcosystemsResolver:
    return EcosystemsResolver(
        timeout=10.0,
        retry_config=RetryConfig(max_attempts=1, base_cooldown_seconds=1.0),
    )


class TestE2EEcosystemsResolver:

    @pytest.mark.asyncio
    async def test_resolve_real_request(self) -> None:
        result = await _resolver().resolve("pkg:pypi/requests")
        _skip_if_unavailable(result)
        assert result.repository_url is not None
        assert result.repository_url.rstrip("/") == "https://github.com/psf/requests"

    @pytest.mark.asyncio
    async def test_resolve_unknown_package(self) -> None:
        result = await _resolver().resolve("pkg:pypi/nonexistent-pkg-xyz-12345")
        _skip_if_unavailable(result)
        assert result.repository_url is None
        assert len(result.warnings) > 0

    @pytest.mark.asyncio
    async def test_resolve_npm_package(self) -> None:
        result = await _resolver().resolve("pkg:npm/express")
        _skip_if_unavailable(result)
        assert result.repository_url is not None
        assert "github.com" in result.repository_url
