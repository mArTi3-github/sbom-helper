from __future__ import annotations

import ssl

import httpx

from ..version import get_app_version

REPOSITORY_URL = "https://github.com/mArTi3-github/sbom-helper"


def build_user_agent() -> str:
    return f"sbom-helper/{get_app_version()} (+{REPOSITORY_URL})"


def create_http_client(
    *,
    timeout: float,
    headers: dict[str, str] | None = None,
    follow_redirects: bool = False,
    verify: bool | ssl.SSLContext = True,
    retries: int = 2,
    connect_timeout: float = 5.0,
) -> httpx.AsyncClient:
    transport = httpx.AsyncHTTPTransport(retries=retries, verify=verify)
    return httpx.AsyncClient(
        timeout=httpx.Timeout(timeout, connect=connect_timeout),
        headers=headers,
        follow_redirects=follow_redirects,
        transport=transport,
    )
