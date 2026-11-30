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
