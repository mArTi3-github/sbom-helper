# Project Versioning Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add a semver versioning system to sbom-helper: `pyproject.toml` is the single source of truth starting at `1.0.0`, the backend exposes `GET /api/v1/version` with git-sha and build date, the Vue footer shows the version, and `scripts/bump-version.sh` + documented rules grow the version on every improvement task.

**Architecture:** The backend reads the version from `pyproject.toml` at runtime (installed metadata only as fallback) and serves it with build metadata injected at Docker build time via compose build-args exported by `update.sh`. The frontend fetches the endpoint at runtime and renders it in the existing footer, so version changes never require a frontend rebuild.

**Tech Stack:** Python 3.11 / FastAPI / pytest; Vue 3 / Pinia / vue-i18n / vitest; Bash; Docker Compose.

**Spec:** `docs/superpowers/specs/2026-12-07-project-versioning-design.md`

## Global Constraints

- Single source of truth: `[project] version` in `pyproject.toml`; initial baseline `1.0.0`.
- Endpoint: `GET /api/v1/version` → `{"version": str, "git_sha": str | null, "build_date": str | null}`. Do not change `/health`.
- Env var names: backend reads `SBOM_GIT_SHA` and `SBOM_BUILD_DATE`; compose build-args are `GIT_SHA` and `BUILD_DATE`. Empty string means `None`.
- Footer format: `vX.Y.Z · <sha7> · YYYY-MM-DD`, omitting absent parts; hidden entirely on fetch error.
- Semver rule: breaking → `major`, new capability → `minor`, fix/refactor/docs/infra/tests → `patch`; every improvement task bumps at least `patch`; version never decreases.
- Python: `from __future__ import annotations`, `ruff` line length ≤ 100.
- Frontend: Vue 3 + vitest; new user-facing strings added to both `en.json` and `ru.json`.
- `.dockerignore` excludes `.git`; build metadata must come from `update.sh` env → compose `build.args` → Dockerfile `ARG`/`ENV`.
- Commands: backend tests via `.venv/bin/python -m pytest -q`; frontend via `npm --prefix frontend run test`.

## Review Focus

- **Missing build metadata** (manual `docker compose up` without `update.sh`): version must still display, sha/date omitted, no crash. Covered by Task 2 (endpoint nulls) and Task 4 (component omits parts).
- **Stale editable-install metadata vs `pyproject.toml`**: the app must show the file version, not the old dist-info version. Covered by Task 1.
- **Frontend fetch failure / older backend without the endpoint**: footer must stay intact and show no error. Covered by Task 4.
- **Malformed or missing `pyproject.toml`**: must fall back to installed metadata, no crash. Covered by Task 1.
- **Invalid bump input / non-semver current version**: script must exit non-zero without modifying files. Covered by Task 5.
- **SPA mount at `/` shadowing the API**: `GET /api/v1/version` must still resolve. Covered by Task 2.

---

### Task 1: Backend version source module + baseline 1.0.0

**Files:**
- Create: `src/purl_resolver/version.py`
- Create: `tests/test_version.py`
- Modify: `pyproject.toml:3`
- Modify: `frontend/package.json:4`

**Interfaces:**
- Produces:
  - `_PYPROJECT_PATH: pathlib.Path` (module global, monkeypatchable by tests)
  - `get_app_version() -> str` (`functools.lru_cache`; exposes `.cache_clear()`)
  - `get_git_sha() -> str | None`
  - `get_build_date() -> str | None`
  - `get_build_info() -> dict[str, str | None]`

- [ ] **Step 1: Write the failing tests**

Create `tests/test_version.py`:

```python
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
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `.venv/bin/python -m pytest -q tests/test_version.py`
Expected: FAIL/collection error — `ModuleNotFoundError: No module named 'purl_resolver.version'`.

- [ ] **Step 3: Implement `src/purl_resolver/version.py`**

Use a `src/`-layout path (`parents[2]` resolves to the repo root locally and `/app` in the image). File-first precedence is required; call `importlib.metadata.version` via the module attribute so it stays monkeypatchable.

```python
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
```

- [ ] **Step 4: Set baseline version 1.0.0**

In `pyproject.toml` change `version = "0.1.0"` to `version = "1.0.0"`. In `frontend/package.json` change `"version": "0.0.0"` to `"version": "1.0.0"`.

- [ ] **Step 5: Run tests to verify they pass**

Run: `.venv/bin/python -m pytest -q tests/test_version.py`
Expected: PASS (6 passed).

- [ ] **Step 6: Commit**

```bash
git add pyproject.toml frontend/package.json src/purl_resolver/version.py tests/test_version.py
git commit -m "feat(version): read app version from pyproject, baseline 1.0.0"
```

---

### Task 2: Backend `GET /api/v1/version` endpoint

**Files:**
- Create: `src/purl_resolver/routes/version.py`
- Modify: `src/purl_resolver/router.py`
- Test: `tests/test_api.py` (add `TestVersion`)

**Interfaces:**
- Consumes: `get_build_info()` from Task 1.
- Produces: route `GET /api/v1/version`.

- [ ] **Step 1: Write the failing tests**

Add to `tests/test_api.py` (keep existing imports; add `from pathlib import Path` and `from starlette.staticfiles import StaticFiles`):

```python
class TestVersion:
    def test_version_returns_version(self, client: TestClient, monkeypatch) -> None:
        monkeypatch.delenv("SBOM_GIT_SHA", raising=False)
        monkeypatch.delenv("SBOM_BUILD_DATE", raising=False)
        response = client.get("/api/v1/version")
        assert response.status_code == 200
        data = response.json()
        assert set(data) == {"version", "git_sha", "build_date"}
        assert isinstance(data["version"], str) and data["version"]
        assert data["git_sha"] is None
        assert data["build_date"] is None

    def test_version_includes_build_metadata(self, client: TestClient, monkeypatch) -> None:
        monkeypatch.setenv("SBOM_GIT_SHA", "abc1234")
        monkeypatch.setenv("SBOM_BUILD_DATE", "2026-12-07T00:00:00Z")
        data = client.get("/api/v1/version").json()
        assert data["git_sha"] == "abc1234"
        assert data["build_date"] == "2026-12-07T00:00:00Z"

    def test_version_not_shadowed_by_spa_mount(self, tmp_path: Path) -> None:
        (tmp_path / "index.html").write_text("ok", encoding="utf-8")
        app = FastAPI()
        app.include_router(router)
        app.mount("/", StaticFiles(directory=str(tmp_path), html=True), name="spa")
        with TestClient(app) as client:
            assert client.get("/api/v1/version").status_code == 200
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `.venv/bin/python -m pytest -q tests/test_api.py::TestVersion`
Expected: FAIL — 404 for `/api/v1/version`.

- [ ] **Step 3: Implement the route and register it**

Create `src/purl_resolver/routes/version.py`:

```python
from __future__ import annotations

from fastapi import APIRouter
from fastapi.responses import JSONResponse

from ..version import get_build_info

router = APIRouter()


@router.get("/api/v1/version")
async def version() -> JSONResponse:
    return JSONResponse(content=get_build_info())
```

In `src/purl_resolver/router.py` add `from .routes.version import router as version_router` with the other route imports, and `router.include_router(version_router)` with the other `include_router` calls.

- [ ] **Step 4: Run tests to verify they pass**

Run: `.venv/bin/python -m pytest -q tests/test_api.py::TestVersion tests/test_api.py::TestHealth`
Expected: PASS. `/health` unchanged.

- [ ] **Step 5: Commit**

```bash
git add src/purl_resolver/routes/version.py src/purl_resolver/router.py tests/test_api.py
git commit -m "feat(api): expose GET /api/v1/version"
```

---

### Task 3: Build metadata plumbing (Dockerfile, compose, update.sh)

**Files:**
- Modify: `Dockerfile`
- Modify: `docker-compose.yml`
- Modify: `scripts/update.sh`
- Test: `tests/test_update_script.py`

**Interfaces:**
- Produces: image env `SBOM_GIT_SHA`, `SBOM_BUILD_DATE`, fed by compose `build.args` `GIT_SHA`, `BUILD_DATE`, exported by `update.sh`.

- [ ] **Step 1: Write the failing tests**

Add to `tests/test_update_script.py`:

```python
def test_dockerfile_declares_build_metadata_args() -> None:
    text = (REPO_ROOT / "Dockerfile").read_text()
    assert "ARG GIT_SHA=" in text
    assert "ARG BUILD_DATE=" in text
    assert "ENV SBOM_GIT_SHA=${GIT_SHA}" in text
    assert "ENV SBOM_BUILD_DATE=${BUILD_DATE}" in text


def test_compose_passes_build_metadata_args() -> None:
    text = (REPO_ROOT / "docker-compose.yml").read_text()
    assert "GIT_SHA: ${GIT_SHA:-}" in text
    assert "BUILD_DATE: ${BUILD_DATE:-}" in text


def test_build_receives_git_sha_and_build_date(make_deploy: DeployFixture) -> None:
    fx = make_deploy
    fx.commit_target({"src/new.txt": "target\n"})
    result = fx.run_update()
    assert result.returncode == 0, result.stdout + result.stderr
    lines = [line for line in fx.env_log.read_text().splitlines() if line.strip()]
    assert lines, "build env was not captured"
    sha, build_date = lines[-1].split(" ", 1)
    assert sha == fx.head()
    assert build_date.endswith("Z") and "T" in build_date
```

Also extend the harness in the same file:

- In `DeployFixture.__init__`, after `self.docker_log = root / "docker.log"`, add `self.env_log = root / "docker-env.log"`.
- In `_write_docker_stub`, at the top of the generated script after `set -u`, add:

```bash
if [ "${DOCKER_ENV_LOG:-}" != "" ]; then
  case "$*" in
    *"up -d --build"*) printf '%s %s\n' "${GIT_SHA:-}" "${BUILD_DATE:-}" >> "$DOCKER_ENV_LOG" ;;
  esac
fi
```

- In `run_update`, alongside `merged["DOCKER_LOG"] = ...`, add `merged["DOCKER_ENV_LOG"] = str(self.env_log)`; alongside `self.docker_log.write_text("")`, add `self.env_log.write_text("")`.

- [ ] **Step 2: Run tests to verify they fail**

Run: `.venv/bin/python -m pytest -q tests/test_update_script.py -k "build_metadata or receives_git_sha"`
Expected: FAIL — missing ARG/args, no env captured.

- [ ] **Step 3: Implement the plumbing**

`Dockerfile` prod stage — add after `FROM python:3.12-slim AS prod`:

```dockerfile
ARG GIT_SHA=""
ARG BUILD_DATE=""
```

and before `ENTRYPOINT`, add (two separate lines so each is greppable and
independent):

```dockerfile
ENV SBOM_GIT_SHA=${GIT_SHA}
ENV SBOM_BUILD_DATE=${BUILD_DATE}
```

`docker-compose.yml` — under `app.build` add the args block:

```yaml
    build:
      context: .
      args:
        GIT_SHA: ${GIT_SHA:-}
        BUILD_DATE: ${BUILD_DATE:-}
```

`scripts/update.sh` — in section 3, immediately before the `docker compose … up -d --build` call (after `DEPLOY_STARTED=true`), add:

```bash
export GIT_SHA="$(git rev-parse HEAD)"
export BUILD_DATE="$(date -u +%Y-%m-%dT%H:%M:%SZ)"
log "Build metadata: GIT_SHA=${GIT_SHA} BUILD_DATE=${BUILD_DATE}."
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `.venv/bin/python -m pytest -q tests/test_update_script.py`
Expected: PASS (existing deploy tests plus the three new ones).

- [ ] **Step 5: Commit**

```bash
git add Dockerfile docker-compose.yml scripts/update.sh tests/test_update_script.py
git commit -m "build: pass git sha and build date into the image"
```

---

### Task 4: Frontend version API, footer component, i18n

**Files:**
- Create: `frontend/src/api/version.ts`
- Create: `frontend/src/components/AppVersion.vue`
- Create: `frontend/src/components/AppVersion.test.ts`
- Modify: `frontend/src/App.vue`
- Modify: `frontend/src/i18n/locales/en.json`
- Modify: `frontend/src/i18n/locales/ru.json`

**Interfaces:**
- Consumes: `GET /api/v1/version`.
- Produces: `getVersion(): Promise<VersionInfo>`; component `AppVersion.vue` with root class `.app-version`.

- [ ] **Step 1: Write the failing test**

Create `frontend/src/components/AppVersion.test.ts`:

```ts
import { describe, it, expect, vi, beforeEach } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import { i18n } from '../tests/i18n'
import AppVersion from './AppVersion.vue'
import { getVersion } from '../api/version'

vi.mock('../api/version', () => ({ getVersion: vi.fn() }))

const mocked = vi.mocked(getVersion)

function mountVersion() {
  return mount(AppVersion, { global: { plugins: [i18n] } })
}

describe('AppVersion', () => {
  beforeEach(() => { mocked.mockReset() })

  it('renders version with short sha and date', async () => {
    mocked.mockResolvedValue({
      version: '1.2.3',
      git_sha: 'abcdef1234567890',
      build_date: '2026-12-07T10:00:00Z',
    })
    const wrapper = mountVersion()
    await flushPromises()
    expect(wrapper.text()).toContain('v1.2.3')
    expect(wrapper.text()).toContain('abcdef1')
    expect(wrapper.text()).toContain('2026-12-07')
    expect(wrapper.text()).not.toContain('abcdef1234567890')
  })

  it('omits missing build metadata', async () => {
    mocked.mockResolvedValue({ version: '1.0.0', git_sha: null, build_date: null })
    const wrapper = mountVersion()
    await flushPromises()
    expect(wrapper.text()).toContain('v1.0.0')
    expect(wrapper.find('.app-version-sha').exists()).toBe(false)
    expect(wrapper.find('.app-version-date').exists()).toBe(false)
  })

  it('renders nothing when the request fails', async () => {
    mocked.mockRejectedValue(new Error('offline'))
    const wrapper = mountVersion()
    await flushPromises()
    expect(wrapper.find('.app-version').exists()).toBe(false)
  })
})
```

- [ ] **Step 2: Run test to verify it fails**

Run: `npm --prefix frontend run test -- AppVersion`
Expected: FAIL — cannot resolve `./AppVersion.vue` / `../api/version`.

- [ ] **Step 3: Implement the API client and component**

Create `frontend/src/api/version.ts`:

```ts
import { apiFetch } from './client'

export interface VersionInfo {
  version: string
  git_sha: string | null
  build_date: string | null
}

export function getVersion(): Promise<VersionInfo> {
  return apiFetch<VersionInfo>('/api/v1/version')
}
```

Create `frontend/src/components/AppVersion.vue`:

```vue
<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import { getVersion, type VersionInfo } from '../api/version'

const { t } = useI18n()
const info = ref<VersionInfo | null>(null)

onMounted(async () => {
  try {
    info.value = await getVersion()
  } catch {
    info.value = null
  }
})

function shortSha(sha: string): string {
  return sha.slice(0, 7)
}
</script>

<template>
  <span v-if="info" class="app-version" :title="t('common.appVersion')">
    <span class="app-version-core">v{{ info.version }}</span>
    <span v-if="info.git_sha" class="app-version-sha"> · {{ shortSha(info.git_sha) }}</span>
    <span v-if="info.build_date" class="app-version-date"> · {{ info.build_date.slice(0, 10) }}</span>
  </span>
</template>
```

- [ ] **Step 4: Wire into the footer and add the i18n key**

In `frontend/src/App.vue`: import `AppVersion from './components/AppVersion.vue'`, and inside `<footer class="app-footer">` after the existing `<a>…</a>` add `<span class="app-footer-sep"> · </span><AppVersion />`.

In `frontend/src/i18n/locales/en.json` under `common` add `"appVersion": "Application version"`. In `frontend/src/i18n/locales/ru.json` under `common` add `"appVersion": "Версия приложения"`.

- [ ] **Step 5: Run test to verify it passes**

Run: `npm --prefix frontend run test -- AppVersion`
Expected: PASS (3 passed).

- [ ] **Step 6: Commit**

```bash
git add frontend/src/api/version.ts frontend/src/components/AppVersion.vue frontend/src/components/AppVersion.test.ts frontend/src/App.vue frontend/src/i18n/locales/en.json frontend/src/i18n/locales/ru.json
git commit -m "feat(ui): show app version, git sha and build date in footer"
```

---

### Task 5: `scripts/bump-version.sh` + tests

**Files:**
- Create: `scripts/bump-version.sh`
- Create: `tests/test_bump_version.py`

**Interfaces:**
- Produces: `bash scripts/bump-version.sh <patch|minor|major>` — rewrites `pyproject.toml` and `frontend/package.json`, prints `old → new`, exits non-zero on bad input, does not commit.

- [ ] **Step 1: Write the failing test**

Create `tests/test_bump_version.py`:

```python
from __future__ import annotations

import json
import shutil
import subprocess
import tomllib
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPT = REPO_ROOT / "scripts" / "bump-version.sh"


def _make_project(tmp_path: Path) -> Path:
    (tmp_path / "frontend").mkdir()
    (tmp_path / "scripts").mkdir()
    (tmp_path / "pyproject.toml").write_text('[project]\nname = "x"\nversion = "1.2.3"\n')
    (tmp_path / "frontend" / "package.json").write_text('{\n  "version": "1.2.3"\n}\n')
    shutil.copy2(SCRIPT, tmp_path / "scripts" / "bump-version.sh")
    return tmp_path


def _versions(root: Path) -> tuple[str, str]:
    py = tomllib.loads((root / "pyproject.toml").read_text())["project"]["version"]
    js = json.loads((root / "frontend" / "package.json").read_text())["version"]
    return py, js


def _run(root: Path, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["bash", "scripts/bump-version.sh", *args],
        cwd=root,
        text=True,
        capture_output=True,
    )


def test_patch_bump(tmp_path: Path) -> None:
    root = _make_project(tmp_path)
    result = _run(root, "patch")
    assert result.returncode == 0, result.stderr
    assert _versions(root) == ("1.2.4", "1.2.4")


def test_minor_bump(tmp_path: Path) -> None:
    root = _make_project(tmp_path)
    result = _run(root, "minor")
    assert result.returncode == 0, result.stderr
    assert _versions(root) == ("1.3.0", "1.3.0")


def test_major_bump(tmp_path: Path) -> None:
    root = _make_project(tmp_path)
    result = _run(root, "major")
    assert result.returncode == 0, result.stderr
    assert _versions(root) == ("2.0.0", "2.0.0")


def test_invalid_argument_fails_without_change(tmp_path: Path) -> None:
    root = _make_project(tmp_path)
    result = _run(root, "banana")
    assert result.returncode != 0
    assert _versions(root) == ("1.2.3", "1.2.3")


def test_non_semver_current_version_fails(tmp_path: Path) -> None:
    root = _make_project(tmp_path)
    (root / "pyproject.toml").write_text('[project]\nversion = "dev"\n')
    result = _run(root, "patch")
    assert result.returncode != 0
```

- [ ] **Step 2: Run test to verify it fails**

Run: `.venv/bin/python -m pytest -q tests/test_bump_version.py`
Expected: FAIL — script missing.

- [ ] **Step 3: Implement `scripts/bump-version.sh`**

```bash
#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
PYPROJECT="$SCRIPT_DIR/pyproject.toml"
PACKAGE="$SCRIPT_DIR/frontend/package.json"

level="${1:-}"
case "$level" in
  patch|minor|major) ;;
  *) echo "Usage: $0 <patch|minor|major>" >&2; exit 1 ;;
esac

current="$(sed -n 's/^version = "\(.*\)"/\1/p' "$PYPROJECT" | head -n1)"
if ! [[ "$current" =~ ^([0-9]+)\.([0-9]+)\.([0-9]+)$ ]]; then
  echo "Cannot parse current version '$current' from $PYPROJECT" >&2
  exit 1
fi
major="${BASH_REMATCH[1]}"
minor="${BASH_REMATCH[2]}"
patch="${BASH_REMATCH[3]}"

case "$level" in
  major) major=$((major + 1)); minor=0; patch=0 ;;
  minor) minor=$((minor + 1)); patch=0 ;;
  patch) patch=$((patch + 1)) ;;
esac
next="$major.$minor.$patch"

sed -i "s/^version = \".*\"/version = \"$next\"/" "$PYPROJECT"
if [ -f "$PACKAGE" ]; then
  sed -i "0,/\"version\": \"[^\"]*\"/s//\"version\": \"$next\"/" "$PACKAGE"
fi

echo "Version bumped: $current -> $next"
echo "Include $PYPROJECT and $PACKAGE in this task's commit."
```

Make it executable: `chmod +x scripts/bump-version.sh`.

- [ ] **Step 4: Run test to verify it passes**

Run: `.venv/bin/python -m pytest -q tests/test_bump_version.py`
Expected: PASS (5 passed).

- [ ] **Step 5: Commit**

```bash
git add scripts/bump-version.sh tests/test_bump_version.py
git commit -m "feat(scripts): add semver bump-version helper"
```

---

### Task 6: Documentation, specs, and process rules

**Files:**
- Create: `specs/decisions/0011-project-versioning.md`
- Modify: `specs/INDEX.md`
- Modify: `specs/META.md`
- Modify: `specs/contracts/api-contract.md`
- Modify: `specs/domains/web-ui.md`
- Modify: `specs/architecture/layers.md`
- Modify: `AGENTS.md`
- Modify: `CONTEXT.md`

**Interfaces:** none (documentation only).

- [ ] **Step 1: Add the ADR**

Create `specs/decisions/0011-project-versioning.md` using the ADR template: context (need to know what is deployed and track progress), decision (`pyproject.toml` source, baseline `1.0.0`, `GET /api/v1/version`, build metadata via build-args, `bump-version.sh`, semver rule), rationale (rejected `VERSION` file and git-tag/scm), consequences (manual bump choice; `.venv` shows file version because file-first; deploy must commit bump).

- [ ] **Step 2: Update API contract, domain, architecture**

- `specs/contracts/api-contract.md`: add `GET /api/v1/version` → `{version, git_sha, build_date}`; note it is public like `/health` and that `/health` is unchanged.
- `specs/domains/web-ui.md`: note the footer shows `vX.Y.Z · sha7 · YYYY-MM-DD` and hides on fetch failure.
- `specs/architecture/layers.md`: note `purl_resolver/version.py` (file-first read + env build metadata) and compose `build.args` / `update.sh` export.

- [ ] **Step 3: Update INDEX, META, AGENTS, CONTEXT**

- `specs/INDEX.md`: add a task→spec row (e.g. "Change or display project version | `decisions/0011-project-versioning.md`, `contracts/api-contract.md`, `domains/web-ui.md`") and add `0011-project-versioning.md` to the directory listing.
- `specs/META.md`: add `0010-update-script-hardening.md` (currently missing) and `0011-project-versioning.md` to the decisions list.
- `AGENTS.md`: add a "Версионирование" section — source file, semver rule, `scripts/bump-version.sh`, bump at the end of each improvement task inside its commit, baseline `1.0.0`.
- `CONTEXT.md`: add a short "Версия проекта" term pointing to the ADR.

- [ ] **Step 4: Verify cross-references**

Run: `grep -R "0011-project-versioning" specs/INDEX.md specs/META.md`
Expected: matches in both INDEX and META.
Run: `test -f specs/decisions/0011-project-versioning.md && echo OK`
Expected: `OK`. Confirm every path referenced in the edited specs resolves.

- [ ] **Step 5: Commit**

```bash
git add specs/decisions/0011-project-versioning.md specs/INDEX.md specs/META.md specs/contracts/api-contract.md specs/domains/web-ui.md specs/architecture/layers.md AGENTS.md CONTEXT.md
git commit -m "docs: document project versioning"
```

---

### Task 7: Full verification

**Files:** none (fix only if something fails).

- [ ] **Step 1: Backend quick suite**

Run: `.venv/bin/python -m pytest -q`
Expected: PASS.

- [ ] **Step 2: Frontend tests and build**

Run: `npm --prefix frontend run test`
Expected: PASS.
Run: `npm --prefix frontend run build`
Expected: build succeeds.

- [ ] **Step 3: End-to-end suite (mandatory final check)**

Run: `.venv/bin/python -m pytest -q --run-e2e`
Expected: PASS, or e2e tests skip when network/Docker are unavailable. Report skips separately from failures.

- [ ] **Step 4: Confirm the deployed-version invariant manually**

Run: `.venv/bin/python -c "from purl_resolver.version import get_build_info; print(get_build_info())"`
Expected: `version` equals the `pyproject.toml` value (`1.0.0`), `git_sha`/`build_date` are `None` locally without the env vars.
