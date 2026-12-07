from __future__ import annotations

import httpx
import pytest

from purl_resolver.resolver.apk import ApkResolver
from purl_resolver.resolver.depsdev import DepsdevResolver
from purl_resolver.resolver.interface import UpstreamError
from purl_resolver.resolver.llm import LlmResolver
from purl_resolver.resolver.purl2repo import Purl2RepoResolver
from purl_resolver.resolver.retry import RetryConfig
from tests.e2e.support import (
    deepseek_api_key,
    llm_base_url,
    llm_model,
    searxng_url,
)

pytestmark = pytest.mark.e2e

_DEPSDEV_TRANSIENT_PREFIXES = (
    "deps.dev timeout",
    "deps.dev network error",
    "deps.dev error 408",
    "deps.dev error 429",
    "deps.dev error 5",
)


def _skip_if_depsdev_unavailable(result) -> None:
    for warning in result.warnings:
        if warning.startswith(_DEPSDEV_TRANSIENT_PREFIXES):
            pytest.skip(f"deps.dev unavailable: {warning}")


@pytest.mark.asyncio
async def test_purl2repo_resolves_pypi_package() -> None:
    resolver = Purl2RepoResolver(timeout=15.0, use_cache=False)
    try:
        result = await resolver.resolve("pkg:pypi/requests")
    except UpstreamError as exc:
        pytest.skip(f"purl2repo unavailable: {exc}")
    assert result.repository_url == "https://github.com/psf/requests"


@pytest.mark.asyncio
async def test_depsdev_resolves_maven_package() -> None:
    resolver = DepsdevResolver(
        timeout=15.0,
        retry_config=RetryConfig(max_attempts=2, base_cooldown_seconds=1.0),
    )
    result = await resolver.resolve("pkg:maven/org.apache.commons/commons-lang3")
    _skip_if_depsdev_unavailable(result)
    assert result.repository_url == "https://gitbox.apache.org/repos/asf/commons-lang"


@pytest.mark.asyncio
async def test_depsdev_normalizes_npm_git_plus_url() -> None:
    resolver = DepsdevResolver(
        timeout=15.0,
        retry_config=RetryConfig(max_attempts=2, base_cooldown_seconds=1.0),
    )
    result = await resolver.resolve("pkg:npm/express")
    _skip_if_depsdev_unavailable(result)
    assert result.repository_url == "https://github.com/expressjs/express"


@pytest.mark.asyncio
async def test_apk_resolver_is_local() -> None:
    result = await ApkResolver().resolve("pkg:apk/alpine/curl@7.83.0-r0")
    assert result.repository_url == "https://github.com/alpinelinux/aports"


@pytest.mark.asyncio
async def test_llm_resolves_hex_package() -> None:
    base_url = llm_base_url()
    api_key = deepseek_api_key()
    model = llm_model()
    if not (base_url and api_key and model):
        pytest.skip("LLM resolver settings are incomplete")

    searx = searxng_url()
    try:
        async with httpx.AsyncClient(timeout=5.0) as client:
            response = await client.get(
                f"{searx.rstrip('/')}/search",
                params={"q": "test", "format": "json"},
            )
            response.raise_for_status()
    except httpx.HTTPError as exc:
        pytest.skip(f"SearXNG unavailable from this host: {exc}")

    resolver = LlmResolver(
        base_url=base_url,
        api_key=api_key,
        model=model,
        attempts_count=1,
        timeout=120.0,
        searxng_url=searx,
        max_tool_rounds=3,
    )
    result = await resolver.resolve("pkg:hex/jason")
    assert result.repository_url == "https://github.com/michalmuskala/jason"
