from __future__ import annotations

import httpx

from purl_resolver.resolver.http import build_user_agent, create_http_client
from purl_resolver.version import get_app_version


def test_build_user_agent_contains_version_and_repository() -> None:
    assert build_user_agent() == (
        f"sbom-helper/{get_app_version()} "
        "(+https://github.com/mArTi3-github/sbom-helper)"
    )


def test_create_http_client_configures_transport_timeout_and_headers() -> None:
    client = create_http_client(
        timeout=15.0,
        headers={"User-Agent": "test-agent"},
        follow_redirects=True,
    )
    assert client.timeout.connect == 5.0
    assert client.timeout.read == 15.0
    assert client.headers["User-Agent"] == "test-agent"
    assert client.follow_redirects is True
    assert isinstance(client._transport, httpx.AsyncHTTPTransport)
    assert client._transport._pool._retries == 2
