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
        self.env_log = root / "docker-env.log"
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
if [ "${DOCKER_ENV_LOG:-}" != "" ]; then
  case "$*" in
    *"up -d --build"*) printf '%s %s\\n' "${GIT_SHA:-}" "${BUILD_DATE:-}" >> "$DOCKER_ENV_LOG" ;;
  esac
fi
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
        merged["DOCKER_ENV_LOG"] = str(self.env_log)
        merged.update(env or {})
        self.docker_log.write_text("")
        self.env_log.write_text("")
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
