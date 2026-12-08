# API Behavior

This document describes cross-endpoint semantics that OpenAPI cannot express. Request and response shapes live in [`openapi.json`](./openapi.json).

## Participants and base URL

- **Provider**: sbom-helper FastAPI service.
- **Consumers**: Vue SPA, external services, curl and scripts.
- All JSON endpoints live under `/api/v1/`. The base URL has no version prefix.
- Errors use `{"error": "<code>"}` and may include `detail`.

## Batch resolution

`POST /api/v1/resolve/batch` returns one row per input PURL, in input order. The `purl` field in every row is the original input string, not the normalized form.

A row is one of:

- **resolved** — `repository_url` is set, `error` is `null`.
- **unresolved** — `repository_url` is `null`, `error` is `null`, `warnings` explain why.
- **error** — `error` contains a code such as `invalid_purl` or `upstream_error`; `repository_url` is `null`.

A single invalid PURL never fails the whole request. Per-row errors never change the HTTP status.

The request accepts 1 to `batch_max_items` PURLs (configured in Settings, default 100). More than the limit returns `400 batch_too_large`. A failed connectivity probe returns `503 network_unavailable`.

`find_source_archive` enables archive lookup per row. When it is `false`, all `source_archive_*` fields keep their null/empty/false defaults. `force_refresh` is ignored unless `find_source_archive` is `true`; it bypasses only the archive cache, not the versionless repository cache.

## Source archive mode

`source_archive_match` is one of `exact`, `near`, `repository_only`, `not_found`, `no_version`.

`source_archive_reason` is a stable code with this precedence:

1. `no_version`
2. `non_numeric_version`
3. `no_repository`
4. `unsupported_host`
5. `git_error`
6. `archive_check_failed`
7. `no_matching_tag`
8. `internal_error`

`exact` and `near` results are cached. Deterministic negatives (`repository_only` with `unsupported_host` or `no_matching_tag`, `not_found` with `no_repository`) are cached. Transient outcomes (`git_error`, `archive_check_failed`, `internal_error`) are returned per row but not stored, so the next request retries them. `no_version` and `non_numeric_version` are API-only results and are never stored.

Only GitHub repositories with a strict `/{owner}/{repo}` path produce archive links. Constructed URLs are verified with a redirected HEAD request. Unverified URLs are returned as `repository_only` / `archive_check_failed` and are not cached.

Cached archive rows are returned without archive warnings, because warnings are not persisted.

## Error policy

| Status | Meaning |
|---|---|
| 400 | Invalid request, body or file content |
| 404 | Resource not found |
| 409 | Conflict, for example an existing PURL or a job in a terminal state |
| 413 | Uploaded file exceeds the configured limit |
| 422 | Request validation failed |
| 503 | A dependency is unavailable: network, job queue or log buffer |

File endpoints may return `text/plain` errors. JSON endpoints return `ErrorResponse` from OpenAPI.

## Jobs

Job lifecycle: `created` -> `running` -> `completed` | `failed` | `cancelled`.

- `POST /api/v1/jobs/sbom-enrich` returns `202` with `{job_id, status}`.
- `GET /api/v1/jobs/{job_id}` returns progress, summary, results, error and timestamps.
- `GET /api/v1/jobs/{job_id}/result` returns the JSON result file only when the job is `completed`. It returns `400` when the result is not ready and `404` when the job or result file is missing.
- `POST /api/v1/jobs/{job_id}/cancel` returns `{job_id, status: "cancelled"}`. A terminal job returns `409 job_already_terminal`; a missing job returns `404`.
- `DELETE /api/v1/jobs/{job_id}` returns `{job_id, deleted: true}`.
- `GET /api/v1/jobs?limit=&offset=` returns `{jobs: [...]}` without job results.
- If the job queue is unavailable, all job endpoints return `503 job_queue_unavailable`.

## Settings

`GET /api/v1/settings` returns effective settings plus `token_set`, a set of booleans that indicate whether API keys are configured. Secret values are never returned.

`PATCH /api/v1/settings` applies a partial update. Invalid values return `422`. Unknown settings fields, including removed legacy `librariesio_*` fields, are ignored.

Resolver and log-level changes take effect immediately. `job_ttl_hours` is applied to the running job manager.

`POST /api/v1/settings/clear-validation-cache` returns `{"status": "ok"}`.

## DB admin

- `GET /api/v1/db/purls` supports pagination, search, resolver filter, date range and sorting.
- `POST /api/v1/db/purls` returns `201`; an existing PURL returns `409 purl_exists`.
- `PATCH /api/v1/db/purls/{purl}` returns `{ok: true}`; an unknown PURL returns `404`.
- `DELETE /api/v1/db/purls` returns `{deleted: N}`.
- `POST /api/v1/db/import` returns `{imported, skipped, errors}`; invalid CSV returns `400`.
- `POST /api/v1/db/export` returns a `text/csv` attachment.

## SBOM fixing

- `POST /api/v1/sbom/fix` returns `{changed, fixed_sbom, stats, issues}`.
- `GET` and `POST /api/v1/sbom/fix/options` read and save fix options. Saving returns `{status: "saved"}`; invalid options return `400`; a write failure returns `500`.
- `POST /api/v1/sbom/fix/analyze` returns field usage counts.
- Invalid JSON or SBOM returns `400`; oversized uploads return `413`.

## Images list

`POST /api/v1/convert/images-list` returns `{was_transformed, images, images_list}`. Invalid input returns `400`; oversized uploads return `413`.

## Logs and SSE

`GET /api/v1/logs/history` returns snapshot metadata plus entries. Filters: `limit`, `level`, `logger`, `job_id`, `q`. A missing log buffer returns `503 logs_unavailable`.

`GET /api/v1/logs/stream` is an SSE stream:

- Events: `hello`, `reset`, `log`, `dropped`.
- `hello` carries snapshot metadata.
- `reset` carries `reason` (`new_session` or `buffer_overflow`) and snapshot metadata.
- `log` carries a log entry; event IDs are `<session_id>:<seq>`.
- `dropped` reports how many entries were dropped for a slow subscriber.
- `Last-Event-ID` (or `after`) resumes from a sequence. A foreign session token produces `hello` + `reset` with `new_session`.
- A keep-alive comment is sent every 15 seconds.

## Version and health

- `GET /health` returns `{"status": "ok"}`.
- `GET /api/v1/version` returns `version`, `git_sha` and `build_date`. The latter two are `null` when build metadata is not provided.

## SPA routes

`/`, `/sbom-updater`, `/fix-sbom`, `/db-admin`, `/settings`, `/images-list-converter` and `/logs` are SPA routes, not JSON API endpoints. See [`domains/web-ui.md`](../domains/web-ui.md).

## Breaking change checklist

- Regenerate `openapi.json` and commit the snapshot.
- Update this document when cross-endpoint semantics change.
- Bump the project version: major for breaking behavior, minor for new capability, patch otherwise.
