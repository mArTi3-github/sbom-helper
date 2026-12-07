from __future__ import annotations

import pytest

from purl_resolver.resolver.ecosystems import EcosystemsResolver
from purl_resolver.resolver.interface import Resolution
from purl_resolver.resolver.retry import RetryConfig
from tests.e2e.support import ecosystems_api_key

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


def _resolver() -> EcosystemsResolver:
    return EcosystemsResolver(
        api_key=ecosystems_api_key(),
        timeout=15.0,
        retry_config=RetryConfig(max_attempts=3, base_cooldown_seconds=1.0),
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
