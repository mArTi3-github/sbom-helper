# Update Script Hardening Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Make `scripts/update.sh` recover safely from interrupted git updates, keep `searxng/` writable by the deploy user, roll back without rebuilding from the worktree, and continue with a changed version of the script.

**Architecture:** The update flow becomes: fix `searxng/` ownership → fetch and reconcile git state deterministically (fast-forward, reset after an interrupted update, or stash tracked changes) → re-exec a changed `scripts/update.sh` → capture the previous app image → rebuild with `--build` → on failure retag the previous image and run `up -d --no-build`. Compose stops SearXNG from chowning its bind mount.

**Tech Stack:** bash, Docker Compose v2+, pytest (stdlib subprocess helpers, no new dependencies).

**Spec:** `docs/superpowers/specs/2026-11-30-update-script-hardening-design.md`

## Global Constraints

- Keep the CLI: `./scripts/update.sh [-v] [branch]`, default branch `main`.
- No new runtime or test dependencies; tests use Python stdlib and pytest only.
- `.env` stays untracked and is added to `.gitignore`; `.env.example` stays tracked.
- Rollback must use `docker compose up -d --no-build` and must not build from the worktree.
- Keep `pull_policy: build` in `docker-compose.yml`; it is intentional for manual `docker compose up -d`.
- `searxng` keeps running as root; only `FORCE_OWNERSHIP=false` is added.
- Tests are hermetic: temporary git repos and a stub `docker` on `PATH`; no real Docker.
- Backend checks run in `.venv`: `.venv/bin/python -m pytest -q`.
- Do not auto-pop the auto-stash.

## Review Focus

- A previous update left untracked files whose paths are also added by `origin/main`; the next run must reset those paths without touching `.env` or ignored data.
- Local tracked edits exist in a file the update does not change; they must be stashed, the merge must still happen, and the stash must remain unapplied.
- The build or health check fails after a successful build; rollback must restore the captured previous image and must not invoke `--build`.
- The update changes `scripts/update.sh`; the new version must be syntax-checked and executed, with no second re-exec loop.
- `searxng/` is not writable before git operations; it must be fixed via Docker, and a failed fix must abort before git mutates the tree.

---

### Task 1: Test harness and config safeguards

**Files:**
- Create: `tests/test_update_script.py`
- Modify: `.gitignore`
- Modify: `docker-compose.yml`
- Test: `tests/test_update_script.py`

**Interfaces:**
- Produces `DeployFixture` with `commit_target(files: dict[str, str], message: str = "target", script: str | None = None) -> None`, `run_update(*args: str, env: dict[str, str] | None = None) -> subprocess.CompletedProcess[str]`, `docker_calls() -> str`, `head() -> str`, `target_head() -> str`, `stash_list() -> str`, `git(cwd: Path, *args: str) -> subprocess.CompletedProcess[str]`.
- Produces pytest fixture `make_deploy(tmp_path: Path) -> DeployFixture`.
- Later tasks add test functions only; they reuse these helpers.

- [ ] **Step 1: Write the failing config tests and the harness**

Create `tests/test_update_script.py`:

```python
from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
UPDATE_SCRIPT = REPO_ROOT / "scripts" / "update.sh"


class DeployFixture:
    def __init__(self, root: Path) -> None:
        self.root = root
        self.bin = root / "bin"
        self.bin.mkdir()
        self.docker_log = root / "docker.log"
        self._write_docker_stub()

        self.seed = root / "seed"
        self.seed.mkdir()
        (self.seed / "scripts").mkdir()
        shutil.copy2(UPDATE_SCRIPT, self.seed / "scripts" / "update.sh")
        (self.seed / "searxng").mkdir()
        (self.seed / "searxng" / "settings.yml").write_text("use_default_settings: true\n")
        (self.seed / "searxng" / "limiter.toml").write_text("[botdetection]\n")
        (self.seed / "docker-compose.yml").write_text("services: {}\n")
        (self.seed / "README.md").write_text("v1\n")
        (self.seed / ".env.example").write_text("SEARXNG_SECRET=\n")
        (self.seed / ".gitignore").write_text(".env\n")

        self.git(self.seed, "init", "-q", "-b", "main")
        self.git(self.seed, "config", "user.email", "test@example.com")
        self.git(self.seed, "config", "user.name", "Test")
        self.git(self.seed, "add", ".")
        self.git(self.seed, "commit", "-qm", "base")

        self.remote = root / "origin.git"
        subprocess.run(
            ["git", "clone", "-q", "--bare", str(self.seed), str(self.remote)],
            check=True,
        )
        self.git(self.seed, "remote", "add", "origin", str(self.remote))
        self.git(self.seed, "push", "-q", "-u", "origin", "main")

        self.work = root / "work"
        subprocess.run(
            ["git", "clone", "-q", str(self.remote), str(self.work)],
            check=True,
        )
        self.git(self.work, "config", "user.email", "test@example.com")
        self.git(self.work, "config", "user.name", "Test")
        (self.work / ".env").write_text("SEARXNG_SECRET=test\n")

    def _write_docker_stub(self) -> None:
        stub = self.bin / "docker"
        stub.write_text(
            """#!/usr/bin/env bash
set -u
{ printf 'docker'; printf ' %q' "$@"; printf '\\n'; } >> "$DOCKER_LOG"
if [ "${DOCKER_FAIL_MATCH:-}" != "" ]; then
  case "$*" in *"$DOCKER_FAIL_MATCH"*) exit 1 ;; esac
fi
if [ "$1" = "run" ]; then
  for arg in "$@"; do
    case "$arg" in
      *:/target) chmod -R u+w "${arg%:/target}" 2>/dev/null || true ;;
    esac
  done
  exit 0
fi
if [ "$1" = "inspect" ]; then
  echo "${FAKE_CURRENT_IMAGE:-sha256:previous}"
  exit 0
fi
if [ "$1" = "image" ] && [ "$2" = "inspect" ]; then
  echo "${FAKE_CURRENT_IMAGE:-sha256:previous}"
  exit 0
fi
exit 0
"""
        )
        stub.chmod(0o755)

    def git(self, cwd: Path, *args: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            ["git", *args], cwd=cwd, text=True, capture_output=True, check=True
        )

    def commit_target(
        self,
        files: dict[str, str],
        message: str = "target",
        script: str | None = None,
    ) -> None:
        for rel, content in files.items():
            path = self.seed / rel
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(content)
        if script is not None:
            (self.seed / "scripts" / "update.sh").write_text(script)
        self.git(self.seed, "add", ".")
        self.git(self.seed, "commit", "-qm", message)
        self.git(self.seed, "push", "-q", "origin", "main")

    def run_update(
        self, *args: str, env: dict[str, str] | None = None
    ) -> subprocess.CompletedProcess[str]:
        merged = os.environ.copy()
        merged["PATH"] = f"{self.bin}:{merged['PATH']}"
        merged["DOCKER_LOG"] = str(self.docker_log)
        merged.update(env or {})
        self.docker_log.write_text("")
        return subprocess.run(
            ["bash", "scripts/update.sh", *args],
            cwd=self.work,
            text=True,
            capture_output=True,
            env=merged,
            timeout=120,
        )

    def docker_calls(self) -> str:
        return self.docker_log.read_text() if self.docker_log.exists() else ""

    def head(self) -> str:
        return self.git(self.work, "rev-parse", "HEAD").stdout.strip()

    def target_head(self) -> str:
        return self.git(self.seed, "rev-parse", "HEAD").stdout.strip()

    def stash_list(self) -> str:
        return self.git(self.work, "stash", "list").stdout


@pytest.fixture
def make_deploy(tmp_path: Path) -> DeployFixture:
    return DeployFixture(tmp_path)


def test_update_script_parses() -> None:
    result = subprocess.run(
        ["bash", "-n", str(UPDATE_SCRIPT)], text=True, capture_output=True
    )
    assert result.returncode == 0, result.stderr


def test_env_is_gitignored() -> None:
    lines = (REPO_ROOT / ".gitignore").read_text().splitlines()
    assert ".env" in lines


def test_compose_disables_searxng_ownership_chown() -> None:
    text = (REPO_ROOT / "docker-compose.yml").read_text()
    assert "FORCE_OWNERSHIP=false" in text
```

- [ ] **Step 2: Run the tests to verify the config tests fail**

Run: `.venv/bin/python -m pytest -q tests/test_update_script.py`

Expected: `test_env_is_gitignored` and `test_compose_disables_searxng_ownership_chown` FAIL; `test_update_script_parses` PASSES.

- [ ] **Step 3: Add the config changes**

In `.gitignore`, add a line:

```gitignore
.env
```

In `docker-compose.yml`, add `FORCE_OWNERSHIP=false` to the `searxng` service environment, after `SEARXNG_SECRET`:

```yaml
      - SEARXNG_SECRET=${SEARXNG_SECRET:-sbom-helper-internal-fallback-secret}
      - FORCE_OWNERSHIP=false
```

- [ ] **Step 4: Run the tests to verify they pass**

Run: `.venv/bin/python -m pytest -q tests/test_update_script.py`

Expected: all tests PASS.

- [ ] **Step 5: Commit**

```bash
git add .gitignore docker-compose.yml tests/test_update_script.py
git commit -m "fix(deploy): stop searxng from chowning its bind mount"
```

---

### Task 2: Fix `searxng/` ownership before git operations

**Files:**
- Modify: `scripts/update.sh`
- Test: `tests/test_update_script.py`

**Interfaces:**
- Produces `SEARXNG_DIR="$SCRIPT_DIR/searxng"` and `SEARXNG_IMAGE="searxng/searxng:latest"`.
- Produces `ensure_searxng_writable() -> void`; returns non-zero when the directory cannot be made writable.
- Consumes nothing from later tasks. Called after the `.env` secret block and before `git checkout`/`git fetch`.

- [ ] **Step 1: Write the failing tests**

Append to `tests/test_update_script.py`:

```python
def test_unwritable_searxng_is_chowned_via_docker(make_deploy: DeployFixture) -> None:
    if os.geteuid() == 0:
        pytest.skip("root can write to a 0555 directory")
    fx = make_deploy
    fx.commit_target({"src/new.txt": "target\n"})
    searxng_dir = fx.work / "searxng"
    searxng_dir.chmod(0o555)
    try:
        result = fx.run_update()
    finally:
        searxng_dir.chmod(0o755)
    assert result.returncode == 0, result.stdout + result.stderr
    calls = fx.docker_calls()
    assert "run --rm -v" in calls
    assert "chown" in calls
    assert calls.index("chown") < calls.index("pull")


def test_writable_searxng_skips_ownership_fix(make_deploy: DeployFixture) -> None:
    fx = make_deploy
    fx.commit_target({"src/new.txt": "target\n"})
    result = fx.run_update()
    assert result.returncode == 0, result.stdout + result.stderr
    assert "chown" not in fx.docker_calls()
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `.venv/bin/python -m pytest -q tests/test_update_script.py -k "searxng"`

Expected: `test_unwritable_searxng_is_chowned_via_docker` FAILS because no chown call is made; `test_writable_searxng_skips_ownership_fix` PASSES or FAILS depending on the old script, but the first test must fail.

- [ ] **Step 3: Implement the ownership preflight**

In `scripts/update.sh`, add near the configuration block:

```bash
SEARXNG_DIR="$SCRIPT_DIR/searxng"
SEARXNG_IMAGE="searxng/searxng:latest"
```

Add the function before the trap:

```bash
ensure_searxng_writable() {
  [ -d "$SEARXNG_DIR" ] || return 0
  if [ -w "$SEARXNG_DIR" ]; then
    return 0
  fi
  log "searxng/ is not writable by the current user; fixing ownership..."
  if ! docker run --rm -v "$SEARXNG_DIR:/target" --entrypoint chown \
      "$SEARXNG_IMAGE" -R "$(id -u):$(id -g)" /target; then
    error "Could not fix ownership of searxng/; fix it manually and re-run."
    return 1
  fi
  if [ ! -w "$SEARXNG_DIR" ]; then
    error "searxng/ is still not writable after ownership fix."
    return 1
  fi
}
```

Call it after the `.env` secret block and before the existing `git` section:

```bash
ensure_searxng_writable
```

The trap is registered before this call, so a failed chown exits without touching git.

- [ ] **Step 4: Run the tests to verify they pass**

Run: `.venv/bin/python -m pytest -q tests/test_update_script.py -k "searxng"`

Expected: both tests PASS (the unwritable test is skipped when running as root).

- [ ] **Step 5: Commit**

```bash
git add scripts/update.sh tests/test_update_script.py
git commit -m "fix(deploy): restore searxng ownership before git operations"
```

---

### Task 3: Reconcile interrupted git updates safely

**Files:**
- Modify: `scripts/update.sh`
- Test: `tests/test_update_script.py`

**Interfaces:**
- Produces `reconcile_git() -> int`; sets globals `OLD_HEAD`, `TARGET`, `STASH_REF`; returns 1 on divergence. `OLD_HEAD` is captured after `git fetch` and `git checkout`, so the baseline is the target branch.
- Replaces the old `git diff` stash block, `git checkout`, and `git pull`.
- Consumes `BRANCH`, `SEARXNG_DIR`; `ensure_searxng_writable` runs before it.

- [ ] **Step 1: Write the failing tests**

Append to `tests/test_update_script.py`:

```python
def test_clean_fast_forward(make_deploy: DeployFixture) -> None:
    fx = make_deploy
    fx.commit_target({"src/new.txt": "target\n"})
    result = fx.run_update()
    assert result.returncode == 0, result.stdout + result.stderr
    assert fx.head() == fx.target_head()
    assert (fx.work / "src" / "new.txt").read_text() == "target\n"
    assert fx.stash_list() == ""
    assert "up -d --build" in fx.docker_calls()
    assert "--no-build" not in fx.docker_calls()


def test_interrupted_update_with_untracked_collision_is_reset(
    make_deploy: DeployFixture,
) -> None:
    fx = make_deploy
    fx.commit_target({"src/new.txt": "target\n", "src/other.txt": "other\n"})
    (fx.work / "src").mkdir()
    (fx.work / "src" / "new.txt").write_text("partial\n")
    result = fx.run_update()
    assert result.returncode == 0, result.stdout + result.stderr
    assert fx.head() == fx.target_head()
    assert (fx.work / "src" / "new.txt").read_text() == "target\n"
    assert (fx.work / ".env").read_text() == "SEARXNG_SECRET=test\n"
    assert fx.stash_list() == ""
    assert "interrupted update" in result.stdout


def test_interrupted_update_preserves_tracked_edits(
    make_deploy: DeployFixture,
) -> None:
    fx = make_deploy
    fx.commit_target({"src/new.txt": "target\n", "src/other.txt": "other\n"})
    (fx.work / "src").mkdir()
    (fx.work / "src" / "new.txt").write_text("partial\n")
    (fx.work / "README.md").write_text("local edit\n")
    result = fx.run_update()
    assert result.returncode == 0, result.stdout + result.stderr
    assert fx.head() == fx.target_head()
    assert (fx.work / "src" / "new.txt").read_text() == "target\n"
    assert len(fx.stash_list().splitlines()) == 1
    assert fx.git(fx.work, "show", "refs/stash:README.md").stdout == "local edit\n"
    assert "NOT restored automatically" in result.stdout


def test_tracked_changes_are_stashed_and_not_restored(
    make_deploy: DeployFixture,
) -> None:
    fx = make_deploy
    fx.commit_target({"src/new.txt": "target\n"})
    (fx.work / "README.md").write_text("local edit\n")
    result = fx.run_update()
    assert result.returncode == 0, result.stdout + result.stderr
    assert fx.head() == fx.target_head()
    assert len(fx.stash_list().splitlines()) == 1
    assert (fx.work / "README.md").read_text() == "v1\n"
    assert "NOT restored automatically" in result.stdout


def test_diverged_branch_aborts_before_build(make_deploy: DeployFixture) -> None:
    fx = make_deploy
    (fx.work / "README.md").write_text("local commit\n")
    fx.git(fx.work, "commit", "-qam", "local")
    fx.commit_target({"src/new.txt": "target\n"})
    result = fx.run_update()
    assert result.returncode != 0
    assert "diverged" in result.stdout
    assert "up -d --build" not in fx.docker_calls()


def test_switching_branch_uses_branch_head(make_deploy: DeployFixture) -> None:
    fx = make_deploy
    fx.git(fx.work, "checkout", "-q", "-b", "dev")
    (fx.work / "README.md").write_text("dev\n")
    fx.git(fx.work, "commit", "-qam", "dev commit")
    fx.commit_target({"src/new.txt": "target\n"})
    result = fx.run_update("main")
    assert result.returncode == 0, result.stdout + result.stderr
    assert fx.head() == fx.target_head()
    assert (fx.work / "src" / "new.txt").read_text() == "target\n"
    assert (fx.work / "README.md").read_text() == "v1\n"
    assert "diverged" not in result.stdout
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `.venv/bin/python -m pytest -q tests/test_update_script.py -k "fast_forward or interrupted or tracked or diverged or switching"`

Expected: `test_clean_fast_forward` PASSES against the old script (it is the regression baseline); the interrupted-update (both variants), tracked-stash, divergence, and branch-switch tests FAIL because the old script uses `stash pop`, aborts on untracked collisions, and captures `OLD_HEAD` before switching branches.

- [ ] **Step 3: Replace stash/checkout/pull with `reconcile_git`**

In `scripts/update.sh`, remove the old `STASHED` logic, `git checkout`, and `git pull` block. Add globals `OLD_HEAD=""`, `TARGET=""`, `STASH_REF=""` near the other globals.

Implement `reconcile_git`:

```bash
reconcile_git() {
  log "Fetching origin/$BRANCH..."
  git fetch origin "$BRANCH"
  local current_branch
  current_branch="$(git rev-parse --abbrev-ref HEAD)"
  if [ "$current_branch" != "$BRANCH" ]; then
    log "Switching to branch '$BRANCH'..."
    git checkout "$BRANCH"
  fi
  OLD_HEAD="$(git rev-parse HEAD)"
  TARGET="$(git rev-parse "origin/$BRANCH")"
  if [ "$OLD_HEAD" = "$TARGET" ]; then
    log "Already up to date with origin/$BRANCH."
    return 0
  fi
  if ! git merge-base --is-ancestor "$OLD_HEAD" "$TARGET"; then
    error "Local branch has diverged from origin/$BRANCH; manual intervention required."
    return 1
  fi
  local untracked changed collisions
  untracked="$(git ls-files --others --exclude-standard | sort)"
  changed="$(git diff --name-only "$OLD_HEAD" "$TARGET" | sort)"
  collisions=""
  if [ -n "$untracked" ] && [ -n "$changed" ]; then
    collisions="$(comm -12 <(printf '%s\n' "$untracked") <(printf '%s\n' "$changed"))"
  fi
  if [ -n "$collisions" ]; then
    log "Detected an interrupted update; resetting working tree to origin/$BRANCH..."
    debug "Overwriting untracked paths: $collisions"
    if [ -n "$(git diff --name-only "$OLD_HEAD")" ]; then
      log "Uncommitted tracked changes detected — stashing before reset..."
      git stash push -m "auto-stash before interrupted-update repair $(date '+%Y-%m-%d %H:%M:%S')"
      STASH_REF="$(git rev-parse refs/stash)"
      log "Tracked changes saved to stash '$STASH_REF'; they are NOT restored automatically. Restore with: git stash pop $STASH_REF"
    fi
    git reset --hard "$TARGET"
  else
    if [ -n "$(git diff --name-only "$OLD_HEAD")" ]; then
      log "Uncommitted tracked changes detected — stashing..."
      git stash push -m "auto-stash before deploy $(date '+%Y-%m-%d %H:%M:%S')"
      STASH_REF="$(git rev-parse refs/stash)"
      log "Changes saved to stash '$STASH_REF'; they are NOT restored automatically. Restore with: git stash pop $STASH_REF"
    fi
    git merge --ff-only "$TARGET"
  fi
  log "Updated $(git rev-parse --short "$OLD_HEAD")..$(git rev-parse --short "$TARGET")."
}
```

Call it in place of the old git section:

```bash
log "Checking git state..."
ensure_searxng_writable
reconcile_git
```

Remove the final `git stash pop` block entirely.

- [ ] **Step 4: Run the tests to verify they pass**

Run: `.venv/bin/python -m pytest -q tests/test_update_script.py -k "fast_forward or interrupted or tracked or diverged or switching"`

Expected: all six tests PASS.

- [ ] **Step 5: Commit**

```bash
git add scripts/update.sh tests/test_update_script.py
git commit -m "fix(deploy): reconcile interrupted git updates safely"
```

---

### Task 4: Re-exec a changed update script

**Files:**
- Modify: `scripts/update.sh`
- Test: `tests/test_update_script.py`

**Interfaces:**
- Produces `ORIG_ARGS=("$@")` captured before `getopts`.
- Produces `maybe_reexec() -> void`; execs the new `scripts/update.sh` with `SBOM_UPDATE_REEXEC=1` when the file changed between `OLD_HEAD` and current `HEAD`.
- Called after `reconcile_git`, before capturing the previous image and building.

- [ ] **Step 1: Write the failing tests**

Append to `tests/test_update_script.py`:

```python
def test_update_script_self_reexecutes(make_deploy: DeployFixture) -> None:
    fx = make_deploy
    new_script = "#!/usr/bin/env bash\nprintf 'reexec\\n' > reexec-marker\nexit 0\n"
    fx.commit_target({"src/new.txt": "target\n"}, script=new_script)
    result = fx.run_update()
    assert result.returncode == 0, result.stdout + result.stderr
    assert (fx.work / "reexec-marker").read_text() == "reexec\n"
    assert "re-executing updated script" in result.stdout
    assert "up -d --build" not in fx.docker_calls()


def test_broken_updated_script_aborts_before_build(
    make_deploy: DeployFixture,
) -> None:
    fx = make_deploy
    fx.commit_target({"src/new.txt": "target\n"}, script="#!/usr/bin/env bash\nif then\n")
    result = fx.run_update()
    assert result.returncode != 0
    assert "syntax error" in result.stdout
    assert "up -d --build" not in fx.docker_calls()
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `.venv/bin/python -m pytest -q tests/test_update_script.py -k "reexec or broken"`

Expected: both FAIL because the old script continues to build.

- [ ] **Step 3: Implement self-update**

In `scripts/update.sh`, capture the original arguments before `getopts`:

```bash
ORIG_ARGS=("$@")
```

Add the function after `reconcile_git`:

```bash
maybe_reexec() {
  local current
  current="$(git rev-parse HEAD)"
  if git diff --quiet "$OLD_HEAD" "$current" -- scripts/update.sh; then
    return 0
  fi
  if [ "${SBOM_UPDATE_REEXEC:-0}" = "1" ]; then
    log "scripts/update.sh changed again; continuing without another re-exec."
    return 0
  fi
  if ! bash -n "$SCRIPT_DIR/scripts/update.sh"; then
    error "Updated scripts/update.sh has a syntax error; aborting before deploy."
    exit 1
  fi
  log "scripts/update.sh changed — re-executing updated script..."
  export SBOM_UPDATE_REEXEC=1
  exec bash "$SCRIPT_DIR/scripts/update.sh" "${ORIG_ARGS[@]}"
}
```

Call it immediately after `reconcile_git`:

```bash
reconcile_git
maybe_reexec
```

- [ ] **Step 4: Run the tests to verify they pass**

Run: `.venv/bin/python -m pytest -q tests/test_update_script.py -k "reexec or broken"`

Expected: both PASS.

- [ ] **Step 5: Commit**

```bash
git add scripts/update.sh tests/test_update_script.py
git commit -m "feat(deploy): re-exec an updated update script"
```

---

### Task 5: Roll back without rebuilding from the worktree

**Files:**
- Modify: `scripts/update.sh`
- Test: `tests/test_update_script.py`

**Interfaces:**
- Produces globals `PREVIOUS_IMAGE_ID=""` and `DEPLOY_STARTED=false`.
- Produces `capture_previous_image() -> void`.
- Rewrites `cleanup()` to retag `sbom-helper:latest` with `PREVIOUS_IMAGE_ID` and run `up -d --no-build`.
- `capture_previous_image` is called after `maybe_reexec` and before the base-image pull.
- `DEPLOY_STARTED=true` is set immediately before the build command.

- [ ] **Step 1: Write the failing tests**

Append to `tests/test_update_script.py`:

```python
def test_failed_build_rolls_back_without_rebuild(
    make_deploy: DeployFixture,
) -> None:
    fx = make_deploy
    fx.commit_target({"src/new.txt": "target\n"})
    result = fx.run_update(env={"DOCKER_FAIL_MATCH": "--build"})
    assert result.returncode != 0
    calls = fx.docker_calls()
    assert "tag sha256:previous sbom-helper:latest" in calls
    assert "up -d --no-build" in calls
    assert calls.count("--build") == 1
    assert "Rolled back to previous image" in result.stdout


def test_failure_before_deploy_does_not_touch_containers(
    make_deploy: DeployFixture,
) -> None:
    fx = make_deploy
    (fx.work / "README.md").write_text("local commit\n")
    fx.git(fx.work, "commit", "-qam", "local")
    fx.commit_target({"src/new.txt": "target\n"})
    result = fx.run_update()
    assert result.returncode != 0
    calls = fx.docker_calls()
    assert "up -d" not in calls
    assert "tag " not in calls
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `.venv/bin/python -m pytest -q tests/test_update_script.py -k "rolls_back or before_deploy"`

Expected: `test_failed_build_rolls_back_without_rebuild` FAILS because the old cleanup does not tag the previous image; the before-deploy test may pass.

- [ ] **Step 3: Implement image capture and rollback**

In `scripts/update.sh`, add globals:

```bash
PREVIOUS_IMAGE_ID=""
DEPLOY_STARTED=false
```

Add the capture function:

```bash
capture_previous_image() {
  PREVIOUS_IMAGE_ID=""
  if docker inspect -f '{{.Image}}' sbom-helper >/dev/null 2>&1; then
    PREVIOUS_IMAGE_ID="$(docker inspect -f '{{.Image}}' sbom-helper)"
  elif docker image inspect -f '{{.Id}}' sbom-helper:latest >/dev/null 2>&1; then
    PREVIOUS_IMAGE_ID="$(docker image inspect -f '{{.Id}}' sbom-helper:latest)"
  fi
  if [ -n "$PREVIOUS_IMAGE_ID" ]; then
    docker tag "$PREVIOUS_IMAGE_ID" sbom-helper:previous || true
    log "Saved previous app image as sbom-helper:previous ($PREVIOUS_IMAGE_ID)."
  else
    log "No previous app image found; rollback will be unavailable."
  fi
}
```

Replace `cleanup()` with:

```bash
cleanup() {
  local exit_code=$?
  if [ $exit_code -eq 0 ]; then
    return 0
  fi
  if [ "$DEPLOY_STARTED" != true ]; then
    error "Deploy failed before build (exit $exit_code). Containers were not changed."
    return 0
  fi
  error "Deploy failed (exit $exit_code). Attempting rollback..."
  if [ -z "$PREVIOUS_IMAGE_ID" ]; then
    error "No previous app image available — manual intervention required."
    return 0
  fi
  if docker tag "$PREVIOUS_IMAGE_ID" sbom-helper:latest && \
     docker compose "${COMPOSE_FILES[@]}" up -d --no-build --remove-orphans --wait --wait-timeout 120; then
    error "Rolled back to previous image."
  else
    error "Rollback failed — manual intervention required."
  fi
}
```

Call `capture_previous_image` after `maybe_reexec`:

```bash
reconcile_git
maybe_reexec
capture_previous_image
```

Set `DEPLOY_STARTED=true` immediately before the build:

```bash
log "Rebuilding and restarting containers..."
BUILD_START=$(date +%s)
DEPLOY_STARTED=true
```

- [ ] **Step 4: Run the tests to verify they pass**

Run: `.venv/bin/python -m pytest -q tests/test_update_script.py -k "rolls_back or before_deploy"`

Expected: both PASS.

- [ ] **Step 5: Commit**

```bash
git add scripts/update.sh tests/test_update_script.py
git commit -m "fix(deploy): roll back without rebuilding from the worktree"
```

---

### Task 6: Update documentation and specs

**Files:**
- Modify: `README.md` (Updating section)
- Modify: `specs/architecture/layers.md` (Docker Compose section)
- Create: `specs/decisions/0010-update-script-hardening.md`
- Modify: `specs/INDEX.md` (mapping table and directory listing)

**Interfaces:**
- Consumes the behavior implemented in Tasks 1–5. No code interfaces.

- [ ] **Step 1: Write the ADR**

Create `specs/decisions/0010-update-script-hardening.md`:

```markdown
# Update script hardening

## Context

An update on the prod stand failed after `git pull` could not write into the
SearXNG bind mount (`./searxng` was chowned to `searxng:searxng` by the
container). The interrupted fast-forward left new files untracked and some
tracked files modified while `HEAD` stayed behind. The next run stashed the
tracked half of the update, and the rollback rebuilt the now-inconsistent
worktree because `pull_policy: build` forced a build.

## Decision

- Set `FORCE_OWNERSHIP=false` for the `searxng` service and fix the directory
  ownership from `update.sh` via a throwaway container when it is not writable.
- Fetch first, then reconcile deterministically: fast-forward when clean, reset
  to `origin/<branch>` when untracked files collide with the incoming update
  (interrupted update), stash tracked-only local changes without auto-popping,
  and abort when the branch diverged.
- Re-exec `scripts/update.sh` when the update changes it.
- Capture the previous app image before the build and roll back by retagging it
  and running `docker compose up -d --no-build`.

## Rationale

`git pull` is not atomic and an automatic `stash pop` cannot tell legitimate
local edits from a half-applied merge. A non-rebuilding rollback is independent
of the worktree and therefore works even when the build context is broken.

## Consequences

- Interrupted updates are repaired on the next run instead of requiring a manual
  `git reset`.
- Local tracked changes are preserved in a stash but are not restored
  automatically; the operator must apply them.
- The `searxng` bind mount stays owned by the deploy user; SearXNG runs as root
  and reads the files without rewriting them.
- A failed build or health check restores the previous image without rebuilding.
```

- [ ] **Step 2: Update the README Updating section**

Replace the current block:

```bash
./scripts/update.sh         # pulls latest code, rebuilds, redeploys
./scripts/update.sh -v      # verbose mode
```

with the same commands plus a short paragraph:

```markdown
The script fixes `searxng/` ownership if the container left it unwritable, then
fetches `origin/main`. A clean tree is fast-forwarded; if a previous update was
interrupted and left files that the incoming commit also adds, the worktree is
reset to the target; tracked local changes are stashed and are **not** restored
automatically. If the update changes `scripts/update.sh`, the new version is
syntax-checked and re-executed. A failed build or health check rolls back to the
previous app image with `docker compose up -d --no-build`, so rollback does not
rebuild from the worktree.
```

- [ ] **Step 3: Update the architecture spec**

In `specs/architecture/layers.md`, extend the `searxng` Docker Compose bullet with:

```markdown
  The service sets `FORCE_OWNERSHIP=false` so the entrypoint does not chown the
  `./searxng` bind mount; `scripts/update.sh` repairs ownership with a throwaway
  container if an older deployment left it owned by `searxng:searxng`.
```

- [ ] **Step 4: Update `specs/INDEX.md`**

Add to the Task → Spec Mapping table:

```markdown
| Change or troubleshoot `scripts/update.sh` | `architecture/layers.md`, `decisions/0010-update-script-hardening.md` |
```

Add to the Dependency Graph list:

```text
decisions/0010-update-script-hardening.md
```

In the Directory Listing, change the `0009` entry prefix from `└──` to `├──` and
add the new entry after it:

```text
    ├── 0009-source-archive-links.md              — source archive links (separate table, git ls-remote, deterministic matching)
    └── 0010-update-script-hardening.md           — safe update/rollback flow
```

- [ ] **Step 5: Run the full checks**

Run:

```bash
bash -n scripts/update.sh
.venv/bin/python -m pytest -q tests/test_update_script.py
.venv/bin/python -m pytest -q
```

Expected: all PASS. If only e2e tests fail due to external network, rerun with `SKIP_E2E=1`.

- [ ] **Step 6: Commit**

```bash
git add README.md specs/architecture/layers.md specs/INDEX.md specs/decisions/0010-update-script-hardening.md
git commit -m "docs: document update script hardening"
```

---

### Task 7: Whole-branch verification

**Files:**
- No planned edits.

- [ ] **Step 1: Verify the script parses**

Run: `bash -n scripts/update.sh`

Expected: no output, exit 0.

- [ ] **Step 2: Verify Compose interpolation and the new environment value**

Run: `docker compose config | grep -A2 FORCE_OWNERSHIP`

Expected: `FORCE_OWNERSHIP: "false"` for the `searxng` service.

- [ ] **Step 3: Run the full backend suite**

Run: `.venv/bin/python -m pytest -q`

Expected: all PASS. If only `tests/e2e/` fail due to external network, rerun:

```bash
SKIP_E2E=1 .venv/bin/python -m pytest -q
```

- [ ] **Step 4: Confirm the working tree contains only intended changes**

Run: `git status --short` and `git log --oneline -8`

Expected: no unexpected files; commits from Tasks 1–6 present.

- [ ] **Step 5: Commit only if Step 1–4 required a fix**

If no fix was needed, do not create an empty commit.
