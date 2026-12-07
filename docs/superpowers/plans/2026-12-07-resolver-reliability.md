# Resolver Reliability Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Make the resolver chain reliable against the current ecosyste.ms API and flaky network edge, fix deps.dev npm URL normalization, route LLM HTTP clients through the same transport policy, and add live e2e coverage for the working resolvers.

**Architecture:** A small `create_http_client()` factory centralizes transport retries, connect timeout and User-Agent while each resolver keeps ownership of its own client and connection pool. `EcosystemsResolver` sends its optional key as the `apikey` query parameter (the only form the public Packages API honors); `DepsdevResolver` strips `git+` from repository URLs; `LlmResolver` uses the shared factory for its OpenAI and HTTP clients. Live e2e tests use settings/env keys and skip only after real unavailability.

**Tech Stack:** Python 3.11, FastAPI, httpx, pytest/pytest-asyncio, Docker Compose, Vue 3 (regression only).

**Spec:** `docs/superpowers/specs/2026-12-07-resolver-reliability-design.md`

## Global Constraints

- **libraries.io is out of scope:** do not modify `src/purl_resolver/resolver/librariesio.py`, its factory branch, `AppSettings` libraries.io fields, its UI, or its tests. The resolver remains exactly as it is in this session.
- Do not add new user-facing settings or UI controls.
- Do not change the public `/api/v1/resolve` response contract or `/api/v1/settings` schema.
- Version target: `1.0.2` (patch), produced by `scripts/bump-version.sh patch`.
- User-Agent target: `sbom-helper/<version> (+https://github.com/mArTi3-github/sbom-helper)`, version from `purl_resolver.version.get_app_version()`.
- Shared transport policy: `httpx.AsyncHTTPTransport(retries=2)` and `httpx.Timeout(timeout, connect=5.0)`.
- ecosyste.ms key is sent only as `apikey` query; never as `api_key` or a header.
- E2E remains opt-in: `--run-e2e` or `RUN_E2E=1`.
- E2E keys: environment first, then `SettingsStore` (`SETTINGS_FILE` or `./data/settings.json`). Never print or commit keys.
- Backend commands run through `.venv/bin/python`.
- Commits are local; do not push or merge.

## Review Focus

- **ecosyste.ms 429/5xx/timeout:** must surface a `Resolution` warning and never raise through `resolve()`. Covered by Task 2 (`test_429_returns_warning`) plus the existing timeout/5xx/network-error tests.
- **Broken Cloudflare edge (`172.67.146.2`):** the first connection attempt may hang; the transport must retry and e2e must not skip the whole module after one failure. Covered by Task 1 (transport retries assertion) and Task 5 (per-test retries, no module probe).
- **deps.dev npm `git+https://` / `git+ssh://`:** must normalize to an HTTPS repository URL. Covered by Task 3 (pure-function and resolver-level tests).
- **LLM client isolation:** `_fetch_client` must keep `verify=True`, `follow_redirects=False` and the 15 s fetch timeout even after moving to the shared factory. Covered by Task 4 (updated construction test).
- **Empty ecosyste.ms key:** must omit both `apikey` and `api_key` from the request. Covered by Task 2 (`test_no_key_no_api_key_param`).

---

### Task 0: Commit planning artifacts

**Files:**
- Add: `docs/superpowers/specs/2026-12-07-resolver-reliability-design.md`
- Add: `docs/superpowers/plans/2026-12-07-resolver-reliability.md`

**Interfaces:**
- Consumes: nothing.
- Produces: committed spec and plan that later tasks reference.

- [ ] **Step 1: Commit the spec and plan**

```bash
git add docs/superpowers/specs/2026-12-07-resolver-reliability-design.md \
        docs/superpowers/plans/2026-12-07-resolver-reliability.md
git commit -m "docs(plan): add resolver reliability design and plan"
```

---

### Task 1: Shared HTTP client factory

**Files:**
- Create: `src/purl_resolver/resolver/http.py`
- Create: `tests/test_resolver_http.py`

**Interfaces:**
- Consumes: `purl_resolver.version.get_app_version() -> str`.
- Produces:
  - `build_user_agent() -> str`
  - `create_http_client(*, timeout: float, headers: dict[str, str] | None = None, follow_redirects: bool = False, verify: bool | ssl.SSLContext = True, retries: int = 2, connect_timeout: float = 5.0) -> httpx.AsyncClient`

- [ ] **Step 1: Write the failing tests**

```python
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
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `.venv/bin/python -m pytest tests/test_resolver_http.py -v`
Expected: FAIL with `ModuleNotFoundError: No module named 'purl_resolver.resolver.http'`.

- [ ] **Step 3: Implement `src/purl_resolver/resolver/http.py`**

```python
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
```

- [ ] **Step 4: Run the tests to verify they pass**

Run: `.venv/bin/python -m pytest tests/test_resolver_http.py -v`
Expected: PASS (2 tests).

- [ ] **Step 5: Lint and commit**

```bash
.venv/bin/ruff check src/purl_resolver/resolver/http.py tests/test_resolver_http.py
git add src/purl_resolver/resolver/http.py tests/test_resolver_http.py
git commit -m "feat(resolvers): add shared HTTP client factory"
```

---

### Task 2: ecosyste.ms key, User-Agent and shared client

**Files:**
- Modify: `src/purl_resolver/resolver/ecosystems.py`
- Modify: `tests/test_ecosystems_resolver.py`

**Interfaces:**
- Consumes: `build_user_agent()`, `create_http_client(...)` from Task 1.
- Produces: `EcosystemsResolver` keeps its public constructor and `resolve()` contract; request query uses `apikey` when a key is configured.

- [ ] **Step 1: Update the failing tests**

In `tests/test_ecosystems_resolver.py`:

- Import `build_user_agent`:
```python
from purl_resolver.resolver.http import build_user_agent
```
- Replace `TestUserAgent.test_client_sends_descriptive_user_agent` assertion with:
```python
assert r._client.headers.get("User-Agent") == build_user_agent()
```
- Replace `TestApiKey.test_api_key_passed_in_params` assertions with:
```python
params = call_kwargs[1]["params"]
assert params["apikey"] == "test_key_123"
assert "api_key" not in params
```
- Replace `TestApiKey.test_no_key_no_api_key_param` assertion with:
```python
params = call_kwargs[1]["params"]
assert "api_key" not in params
assert "apikey" not in params
```
- Add this test to `TestResolveErrors`:
```python
@pytest.mark.asyncio
async def test_429_returns_warning(self) -> None:
    mock_response = MagicMock()
    mock_response.status_code = 429
    mock_response.raise_for_status.side_effect = httpx.HTTPStatusError(
        "rate limited", request=MagicMock(), response=mock_response
    )

    mock_client = AsyncMock(spec=httpx.AsyncClient)
    mock_client.get.return_value = mock_response

    r = EcosystemsResolver(retry_config=RetryConfig(max_attempts=1))
    r._client = mock_client

    result = await r.resolve("pkg:pypi/requests")
    assert result.repository_url is None
    assert any("429" in w or "error" in w.lower() for w in result.warnings)
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `.venv/bin/python -m pytest tests/test_ecosystems_resolver.py -v`
Expected: FAIL on the User-Agent and `apikey` assertions.

- [ ] **Step 3: Implement the resolver changes**

In `src/purl_resolver/resolver/ecosystems.py`:

- Remove `_USER_AGENT`.
- Import the factory:
```python
from .http import build_user_agent, create_http_client
```
- In `__init__`, replace direct client construction with:
```python
self._client = create_http_client(
    timeout=timeout,
    headers={"User-Agent": build_user_agent()},
)
```
- In `resolve()`, replace the key block with:
```python
params: dict[str, str] = {"purl": purl}
if self._api_key:
    params["apikey"] = self._api_key
```

- [ ] **Step 4: Run the tests to verify they pass**

Run: `.venv/bin/python -m pytest tests/test_ecosystems_resolver.py -v`
Expected: PASS.

- [ ] **Step 5: Lint and commit**

```bash
.venv/bin/ruff check src/purl_resolver/resolver/ecosystems.py tests/test_ecosystems_resolver.py
git add src/purl_resolver/resolver/ecosystems.py tests/test_ecosystems_resolver.py
git commit -m "fix(ecosystems): send apikey query and shared user agent"
```

---

### Task 3: deps.dev `git+` normalization

**Files:**
- Modify: `src/purl_resolver/resolver/depsdev.py`
- Modify: `tests/test_depsdev_resolver.py`

**Interfaces:**
- Consumes: `build_user_agent()`, `create_http_client(...)` from Task 1.
- Produces: `normalize_repository_url(url: str) -> str | None` additionally accepts `git+https://`, `git+http://` and `git+ssh://`.

- [ ] **Step 1: Write the failing tests**

At the top of `tests/test_depsdev_resolver.py`, add:
```python
from purl_resolver.resolver.depsdev import DepsdevResolver, normalize_repository_url
```

Add pure-function tests:
```python
@pytest.mark.parametrize(
    ("url", "expected"),
    [
        (
            "git+https://github.com/expressjs/express.git",
            "https://github.com/expressjs/express",
        ),
        (
            "git+http://github.com/foo/bar",
            "https://github.com/foo/bar",
        ),
        (
            "git+ssh://git@github.com/foo/bar.git",
            "https://github.com/foo/bar",
        ),
        (
            "https://github.com/foo/bar/tree/v1.2.3",
            "https://github.com/foo/bar",
        ),
    ],
)
def test_normalize_repository_url_handles_git_plus(url: str, expected: str) -> None:
    assert normalize_repository_url(url) == expected
```

Add a resolver-level regression test in `TestLinkExtraction`:
```python
@pytest.mark.asyncio
async def test_npm_git_plus_https_is_normalized(self) -> None:
    resolver, get = make_resolver()
    payload = {
        "versionKey": {"system": "NPM", "name": "express", "version": "4.18.2"},
        "links": [
            {
                "label": "SOURCE_REPO",
                "url": "git+https://github.com/expressjs/express.git",
            }
        ],
    }
    get.side_effect = [http_response(200, payload)]
    result = await resolver.resolve("pkg:npm/express@4.18.2")
    assert result.repository_url == "https://github.com/expressjs/express"
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `.venv/bin/python -m pytest tests/test_depsdev_resolver.py -v`
Expected: FAIL on the `git+` cases with `assert None == 'https://...'`.

- [ ] **Step 3: Implement the resolver changes**

In `src/purl_resolver/resolver/depsdev.py`:

- Import the factory:
```python
from .http import build_user_agent, create_http_client
```
- In `__init__`, replace direct client construction with:
```python
self._client = create_http_client(
    timeout=timeout,
    headers={"User-Agent": build_user_agent()},
)
```
- In `normalize_repository_url()`, immediately after `u = u.strip()`, strip the `git+` prefix:
```python
if u.lower().startswith("git+"):
    u = u[4:]
```

- [ ] **Step 4: Run the tests to verify they pass**

Run: `.venv/bin/python -m pytest tests/test_depsdev_resolver.py -v`
Expected: PASS.

- [ ] **Step 5: Lint and commit**

```bash
.venv/bin/ruff check src/purl_resolver/resolver/depsdev.py tests/test_depsdev_resolver.py
git add src/purl_resolver/resolver/depsdev.py tests/test_depsdev_resolver.py
git commit -m "fix(depsdev): normalize git+ repository URLs"
```

---

### Task 4: LLM clients use the shared factory

**Files:**
- Modify: `src/purl_resolver/resolver/llm.py`
- Modify: `tests/test_llm_resolver.py`

**Interfaces:**
- Consumes: `build_user_agent()`, `create_http_client(...)` from Task 1.
- Produces: `LlmResolver` keeps its public constructor and attributes (`_client`, `_http_client`, `_fetch_client`), now built by the factory.

- [ ] **Step 1: Update the failing client-construction test**

In `tests/test_llm_resolver.py`, import `build_user_agent`:
```python
from purl_resolver.resolver.http import build_user_agent
```

Replace `test_fetch_client_is_isolated_and_verifies_tls` with:
```python
def test_fetch_client_is_isolated_and_verifies_tls(self) -> None:
    with (
        patch("purl_resolver.resolver.llm.AsyncOpenAI"),
        patch("purl_resolver.resolver.llm.create_http_client") as http_factory,
    ):
        http_factory.side_effect = [MagicMock(), MagicMock(), MagicMock()]
        resolver = LlmResolver(
            base_url=_BASE_URL,
            api_key=_API_KEY,
            model=_MODEL,
            verify_ssl=False,
            ca_bundle="/etc/ssl/x.pem",
        )
    assert resolver._fetch_client is not resolver._http_client
    assert http_factory.call_args_list[0].kwargs["follow_redirects"] is True
    fetch_kwargs = http_factory.call_args_list[2].kwargs
    assert fetch_kwargs["verify"] is True
    assert fetch_kwargs["follow_redirects"] is False
    assert fetch_kwargs["timeout"] == 15.0
    assert fetch_kwargs["headers"]["User-Agent"] == build_user_agent()
```

- [ ] **Step 2: Run the test to verify it fails**

Run: `.venv/bin/python -m pytest tests/test_llm_resolver.py -v`
Expected: FAIL because `purl_resolver.resolver.llm.create_http_client` does not exist.

- [ ] **Step 3: Implement the resolver changes**

In `src/purl_resolver/resolver/llm.py`:

- Import the factory:
```python
from .http import build_user_agent, create_http_client
```
- In `__init__`, build `headers = {"User-Agent": build_user_agent()}` and replace the three direct client constructions:
```python
self._client = AsyncOpenAI(
    base_url=base_url,
    api_key=api_key,
    timeout=timeout,
    max_retries=0,
    http_client=create_http_client(
        timeout=timeout,
        headers=headers,
        follow_redirects=True,
        verify=self._verify,
    ),
)
self._http_client = create_http_client(
    timeout=timeout,
    headers=headers,
    follow_redirects=True,
    verify=self._verify,
)
self._fetch_client = create_http_client(
    timeout=_FETCH_TIMEOUT,
    headers=headers,
    follow_redirects=False,
    verify=True,
)
```

- [ ] **Step 4: Run the tests to verify they pass**

Run: `.venv/bin/python -m pytest tests/test_llm_resolver.py tests/test_llm_resolver_tools.py -v`
Expected: PASS.

- [ ] **Step 5: Lint and commit**

```bash
.venv/bin/ruff check src/purl_resolver/resolver/llm.py tests/test_llm_resolver.py
git add src/purl_resolver/resolver/llm.py tests/test_llm_resolver.py
git commit -m "refactor(llm): use shared HTTP client factory"
```

---

### Task 5: E2E support module and ecosyste.ms test fix

**Files:**
- Create: `tests/e2e/support.py`
- Modify: `tests/e2e/test_ecosystems.py`

**Interfaces:**
- Consumes: `SettingsStore`, `searxng_settings`.
- Produces:
  - `ecosystems_api_key() -> str | None`
  - `deepseek_api_key() -> str | None`
  - `searxng_url() -> str`
  - `llm_base_url() -> str | None`
  - `llm_model() -> str | None`

- [ ] **Step 1: Record the current false-skip behavior**

Run: `.venv/bin/python -m pytest tests/e2e/test_ecosystems.py -q --run-e2e -rs`
Expected: 3 skipped by the module-level `_require_network` probe (or intermittent skips), proving the current module-level gate.

- [ ] **Step 2: Create `tests/e2e/support.py`**

```python
from __future__ import annotations

import os

from purl_resolver.config import searxng_settings
from purl_resolver.settings_store import SettingsStore


def _env(name: str) -> str | None:
    value = os.environ.get(name, "").strip()
    return value or None


def ecosystems_api_key() -> str | None:
    return _env("ECOSYSTEMS_API_KEY") or SettingsStore().load().ecosystems_api_key


def deepseek_api_key() -> str | None:
    return _env("DEEPSEEK_API_KEY") or SettingsStore().load().llm_resolver_api_key


def searxng_url() -> str:
    return _env("SEARXNG_URL") or searxng_settings.url


def llm_base_url() -> str | None:
    return _env("LLM_BASE_URL") or SettingsStore().load().llm_resolver_base_url


def llm_model() -> str | None:
    return _env("LLM_MODEL") or SettingsStore().load().llm_resolver_model
```

- [ ] **Step 3: Modify `tests/e2e/test_ecosystems.py`**

- Remove the `_require_network` fixture and the now-unused `httpx` / `_API_URL` imports.
- Import the key helper:
```python
from tests.e2e.support import ecosystems_api_key
```
- Replace `_resolver()` with:
```python
def _resolver() -> EcosystemsResolver:
    return EcosystemsResolver(
        api_key=ecosystems_api_key(),
        timeout=15.0,
        retry_config=RetryConfig(max_attempts=3, base_cooldown_seconds=1.0),
    )
```
- Keep `_skip_if_unavailable` and the existing test methods.

- [ ] **Step 4: Run the tests to verify the module no longer skips as a block**

Run: `.venv/bin/python -m pytest tests/e2e/test_ecosystems.py -q --run-e2e -rs`
Expected: tests execute; each passes or skips individually after its own retries. There is no module-level skip.

- [ ] **Step 5: Lint and commit**

```bash
.venv/bin/ruff check tests/e2e/support.py tests/e2e/test_ecosystems.py
git add tests/e2e/support.py tests/e2e/test_ecosystems.py
git commit -m "test(e2e): retry ecosyste.ms and use settings"
```

---

### Task 6: Stand configuration

**Files:**
- Modify: `data/settings.json` (gitignored; no commit)

**Interfaces:**
- Consumes: the code from Tasks 2 and 4.
- Produces: the running stand uses anonymous ecosyste.ms and `deepseek-flash`.

- [ ] **Step 1: Remove the ecosyste.ms key and switch the LLM model**

```bash
python3 - <<'PY'
import json
from pathlib import Path

path = Path("data/settings.json")
data = json.loads(path.read_text(encoding="utf-8"))
data.pop("ecosystems_api_key", None)
data["llm_resolver_model"] = "deepseek-flash"
path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
print("updated")
PY
```

- [ ] **Step 2: Rebuild and restart the app**

```bash
docker compose up -d --build app
```

- [ ] **Step 3: Wait for health**

```bash
for i in $(seq 1 30); do
  if curl -skf https://localhost:8443/health >/dev/null; then echo "healthy"; break; fi
  sleep 2
done
```

- [ ] **Step 4: Verify the settings API**

```bash
curl -sk https://localhost:8443/api/v1/settings | .venv/bin/python -c "
import json, sys
data = json.load(sys.stdin)
assert data['token_set']['ecosystems_api_key'] is False
assert data['llm_resolver_model'] == 'deepseek-flash'
print('settings ok')
"
```

- [ ] **Step 5: Verify the resolver chain inside the container**

```bash
docker compose exec -T app python - <<'PY'
from purl_resolver.config import searxng_settings, settings
from purl_resolver.resolver.factory import build_resolvers
from purl_resolver.settings_store import SettingsStore

s = SettingsStore().load()
print([r.name for r in build_resolvers(settings, s, searxng_settings.url)])
print("ecosystems key:", bool(s.ecosystems_api_key))
print("llm model:", s.llm_resolver_model)
PY
```

Expected: `ecosystems key: False`, `llm model: deepseek-flash`. The chain still contains `libraries.io`; that is intentional and out of scope.

- [ ] **Step 6: No commit**

`data/` is gitignored. Record the verification output in the final report.

---

### Task 7: Live e2e coverage for purl2repo, deps.dev, apk and LLM

**Files:**
- Create: `tests/e2e/test_resolvers_live.py`

**Interfaces:**
- Consumes: resolver classes, `tests.e2e.support`.
- Produces: live e2e tests for `purl2repo`, `deps.dev`, `apk` and `llm`.

- [ ] **Step 1: Write the live tests**

```python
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
    "deps.dev error",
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
```

- [ ] **Step 2: Run the live tests**

Run: `.venv/bin/python -m pytest tests/e2e/test_resolvers_live.py -q --run-e2e -v`
Expected:
- `purl2repo` PASS;
- `depsdev` maven/npm PASS (npm pins the `git+https` fix);
- `apk` PASS;
- `llm` PASS if `SEARXNG_URL` is reachable, otherwise SKIP with `SearXNG unavailable from this host`.

- [ ] **Step 3: Fix any non-transient failures in the owning task**

If deps.dev returns a different repository URL, verify the live API response before changing the assertion. If purl2repo raises a non-network error, fix it or report it; do not hide it with a skip.

- [ ] **Step 4: Lint and commit**

```bash
.venv/bin/ruff check tests/e2e/test_resolvers_live.py
git add tests/e2e/test_resolvers_live.py
git commit -m "test(e2e): cover live resolvers"
```

---

### Task 8: Specs, design docs and version bump

**Files:**
- Modify: `docs/superpowers/specs/2026-06-05-ecosyste-ms-resolver-design.md`
- Modify: `specs/architecture/layers.md`
- Modify: `specs/domains/purl-resolution.md`
- Modify: `specs/decisions/0007-depsdev-as-fallback-resolver.md`
- Modify: `pyproject.toml` and `frontend/package.json` via `scripts/bump-version.sh`

**Interfaces:**
- Consumes: implemented behavior from Tasks 1–4.
- Produces: accurate specs and version `1.0.2`.

- [ ] **Step 1: Update the ecosyste.ms design doc**

In `docs/superpowers/specs/2026-06-05-ecosyste-ms-resolver-design.md`:

- Change the endpoint example to `apikey={optional_key}`.
- Replace the Authentication paragraph: the public Packages API honors `apikey` query; `api_key` and header forms are ignored; anonymous limit is 5000/hour; the current free key limit is 300/hour; invalid keys fall back to anonymous.
- Update the UI description and settings-table text to say the key is optional and sent as `apikey`; limits depend on the plan.
- Replace the stale “Rate limiting: Not implemented” line with the configurable
  `ecosystems_max_requests_per_second` client-side limiter.

- [ ] **Step 2: Update the architecture spec**

In `specs/architecture/layers.md`, update the `ecosystems.py` bullet:

- User-Agent: `sbom-helper/<version> (+https://github.com/mArTi3-github/sbom-helper)`.
- API key: optional `apikey` query parameter.
- HTTP client: `create_http_client()` with `AsyncHTTPTransport(retries=2)` and `connect_timeout=5.0`.
- Remove the `sbom-helper/0.1.0` literal and the “no API key required (optional for higher rate limits)” wording.

- [ ] **Step 3: Update the resolution domain spec**

In `specs/domains/purl-resolution.md`:

- Update the `ecosystems.py` description to mention optional `apikey` query and the anonymous 5000/hour limit.
- Update the factory bullet to say the ecosyste.ms key is optional via `apikey`.
- Update the settings table:
  - `ecosystems_api_key`: optional, sent as `apikey`; anonymous 5000/hour; key limits depend on plan.
  - `retry_max_attempts`: include deps.dev alongside ecosyste.ms and libraries.io.
- Do not change libraries.io rows or descriptions.

- [ ] **Step 4: Update the deps.dev decision record**

In `specs/decisions/0007-depsdev-as-fallback-resolver.md`, note that
`git+https://`, `git+http://` and `git+ssh://` SOURCE_REPO URLs are normalized
to HTTPS.

- [ ] **Step 5: Bump the version**

```bash
scripts/bump-version.sh patch
```

- [ ] **Step 6: Verify version and specs**

```bash
grep '^version = ' pyproject.toml
node -p "require('./frontend/package.json').version"
.venv/bin/python scripts/check_specs.py
```

Expected: `1.0.2` in both files; `check_specs.py` passes.

- [ ] **Step 7: Commit**

```bash
git add docs/superpowers/specs/2026-06-05-ecosyste-ms-resolver-design.md \
        specs/architecture/layers.md \
        specs/domains/purl-resolution.md \
        specs/decisions/0007-depsdev-as-fallback-resolver.md \
        pyproject.toml frontend/package.json
git commit -m "docs(specs): document resolver key, retries and depsdev normalization"
```

---

### Task 9: Final verification

**Files:**
- No planned file changes.

**Interfaces:**
- Consumes: all prior tasks.
- Produces: verified final state and a report.

- [ ] **Step 1: Run the fast unit suite**

Run: `.venv/bin/python -m pytest -q`
Expected: all tests pass; e2e skipped by default.

- [ ] **Step 2: Run the full e2e suite from the host**

Run: `.venv/bin/python -m pytest -q --run-e2e -rs`
Expected:
- ecosyste.ms, purl2repo, deps.dev and apk tests pass;
- LLM e2e skips with a clear “SearXNG unavailable from this host” reason;
- no skips caused by the old module-level ecosyste.ms probe.

- [ ] **Step 3: Run the LLM smoke test inside the container**

```bash
docker compose exec -T app python - <<'PY'
import asyncio

from purl_resolver.config import searxng_settings
from purl_resolver.resolver.llm import LlmResolver
from purl_resolver.settings_store import SettingsStore

s = SettingsStore().load()
resolver = LlmResolver(
    base_url=s.llm_resolver_base_url,
    api_key=s.llm_resolver_api_key,
    model=s.llm_resolver_model,
    attempts_count=1,
    timeout=120.0,
    searxng_url=searxng_settings.url,
    max_tool_rounds=3,
)

async def main() -> None:
    result = await resolver.resolve("pkg:hex/jason")
    print(result.repository_url, result.warnings)
    assert result.repository_url == "https://github.com/michalmuskala/jason"

asyncio.run(main())
PY
```

Expected: `https://github.com/michalmuskala/jason` and no warnings.

- [ ] **Step 4: Run the remaining checks**

```bash
.venv/bin/python scripts/check_specs.py
npm --prefix frontend run test
npm --prefix frontend run build
.venv/bin/ruff check src tests
```

Expected: all pass.

- [ ] **Step 5: Inspect the worktree**

```bash
git status --short
git log --oneline -10
```

Expected: only intentional commits; no `data/settings.json`, keys or build artifacts staged.

- [ ] **Step 6: Report**

Report the exact commands and outcomes, including which e2e tests were skipped and why. Do not report a skipped LLM test as a failure.
