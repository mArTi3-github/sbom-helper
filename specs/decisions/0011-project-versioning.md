# Project versioning

## Context

The project had no version discipline: `pyproject.toml` held `0.1.0`,
`frontend/package.json` held an unused `0.0.0`, the web UI showed no version,
and no process raised it. Two needs motivate versioning:

1. **Know what is actually deployed and which build a bug report refers to.**
   A version number visible in the UI, plus the git SHA and build date of the
   concrete deployed image.
2. **Track internal progress.** The version must move with every improvement
   task so the number shows forward motion.

Given the long history of the project, counting starts at **`1.0.0`**, not
`0.1.0`; this task establishes that baseline. Constraints:

- `.git` is excluded from the Docker build context, and before this change
  `scripts/update.sh` built without build arguments, so the SHA and date cannot
  be read from git history inside the container. They must be passed from the
  host at build time.
- The frontend must read the version at runtime, so changing the version does
  not require rebuilding the frontend.
- `/health` is used by the Docker `HEALTHCHECK` and must stay unchanged.

## Decision

- **Single source of truth** is `[project] version` in `pyproject.toml`, with
  baseline `1.0.0`. `frontend/package.json` is not read by the application; the
  bump script only synchronizes it to avoid a dead stale version. Only
  `pyproject.toml` is authoritative.
- **Backend reading** (`src/purl_resolver/version.py`): `get_app_version()`
  resolves `pyproject.toml` from the src-layout parent, else the process CWD
  (`/app` in the image), else installed metadata, and reads `[project] version`
  from it first via `tomllib`; it falls back to
  `importlib.metadata.version("sbom-helper")` only when the file is absent,
  unreadable, unparsable, or missing `[project] version`; the result is cached
  once per process. `get_git_sha()` and `get_build_date()` read `SBOM_GIT_SHA`
  and `SBOM_BUILD_DATE`, treating an empty value as `null`; `get_build_info()`
  returns all three fields.
- **Endpoint**: `GET /api/v1/version` returns
  `{"version": str, "git_sha": str | null, "build_date": str | null}`. It is
  public like `/health`, and `/health` is unchanged.
- **Build metadata**: `scripts/update.sh` exports `GIT_SHA` and `BUILD_DATE`
  before the build; `docker-compose.yml` passes them as `build.args`; the
  Dockerfile declares `ARG` and maps them to `ENV SBOM_GIT_SHA` /
  `ENV SBOM_BUILD_DATE` in the runtime stage. A manual build without these
  values yields `null` metadata and the app still works.
- **UI**: the footer shows `vX.Y.Z · <sha7> · YYYY-MM-DD`, omitting absent
  parts (short SHA is the first 7 characters; date is the `YYYY-MM-DD` part of
  the ISO build date) and rendering nothing when the fetch fails.
- **Bump process**: `scripts/bump-version.sh <patch|minor|major>` rewrites
  `pyproject.toml` and `frontend/package.json` and does not commit or push.
- **Level rule**: breaking behavior/contract change → `major`; new
  functionality/capability → `minor`; fix, refactor, documentation,
  infrastructure, tests → `patch`. Every improvement task bumps at least
  `patch`, the bump belongs to that task's commit, and the version never
  decreases.

## Rationale

- `pyproject.toml` is already the canonical location for the Python package
  version and is consumed by packaging, so using it avoids a second source.
- Reading the file first (rather than installed distribution metadata) keeps a
  local editable `.venv` in sync immediately after a bump: installed metadata is
  frozen at `pip install` time and lags behind, while `pyproject.toml` is the
  source of truth. Resolving the path from the src-layout parent, else the
  process CWD (`/app` in the image), keeps the same behavior in a source
  checkout and in the non-editable image install. The metadata fallback only
  covers a file that is absent, unreadable, unparsable, or missing
  `[project] version`.
- Serving the version over HTTP and fetching it at runtime keeps one source and
  avoids rebuilding the frontend for each bump.
- A separate root `VERSION` file was rejected: explicit and language-agnostic,
  but it adds a new entity and glue to setuptools/`pyproject` for a single
  Python package, with no benefit. It would only pay off if other artifacts
  shared the same version.
- Git tags / `git describe` / `setuptools_scm` were rejected: the version would
  be tied to a release rather than to a task, every task would need a tag, and
  `.git` is absent from the Docker build context. This contradicts the
  "grows with every task" requirement.
- Keeping the bump manual (no release automation) is appropriate at the current
  stage: the developer explicitly chooses the semver level, so the number stays
  meaningful without CI machinery.

## Consequences

- The bump level is a manual judgement; choosing too low understates progress.
  The rule in `AGENTS.md` makes the minimum (`patch`) and the mapping explicit.
- Because the file is read first, the running app reports the bumped version
  even when the local `.venv` still has older installed metadata.
- The bump must be committed as part of the task: deploys come from
  `origin/main` via `scripts/update.sh`, so an uncommitted bump is not deployed.
- Build metadata is optional. A manual `docker compose up --build` without
  `update.sh` produces `null` `git_sha`/`build_date`; the version still renders.
- `frontend/package.json` version is cosmetic and synchronized by the script; it
  is never a runtime source.
- The endpoint is public, matching the rest of the internal API; exposing the
  build SHA is acceptable inside the trusted network.
