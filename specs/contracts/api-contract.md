# HTTP API Contract

## Participants

- **Provider**: sbom-helper service (FastAPI)
- **Consumer**: Any HTTP client (browser Vue SPA, curl, scripts)

## Base URL

All API endpoints are served from the root path. No version prefix in the base URL — versioning is in the path (`/api/v1/`).

## Endpoints

### `POST /api/v1/resolve/batch`

Resolve one or more PURLs to their repository URLs. Returns one result row per input PURL, in input order. Optionally returns a source archive download link for the version named in each PURL.

#### Request

```json
{
  "purls": ["pkg:pypi/requests@2.31.0", "pkg:pypi/flask@3.0.0"],
  "find_source_archive": false,
  "force_refresh": false
}
```

- `purls`: required, non-empty list of strings (1 to `batch_max_items` items, configurable in settings, default 100).
- `find_source_archive`: optional boolean, default `false`. When `true`, each error-free row receives the `source_archive_*` fields; when `false`, no archive lookup runs and those fields keep their null/empty defaults.
- `force_refresh`: optional boolean, default `false`. When `true` together with `find_source_archive: true`, the `purl_source_archives` cache is bypassed for the request and archive lookups are recomputed; the versionless repository cache is still used. Ignored when `find_source_archive` is `false`.
- Each item's `purl` field in the response contains the original input string (with version), not the normalized form.

#### Success Response (200)

```json
{
  "results": [
    {
      "purl": "pkg:pypi/requests@2.31.0",
      "repository_url": "https://github.com/psf/requests",
      "warnings": [],
      "resolver": "purl2repo",
      "found_by": "resolver",
      "resolved_at": "2026-05-31T12:00:00Z",
      "error": null,
      "source_archive_url": null,
      "source_archive_commit_url": null,
      "source_archive_commit_sha": null,
      "source_archive_match": null,
      "source_archive_reason": null,
      "source_archive_ref": null,
      "source_archive_ref_type": null,
      "source_archive_matched_version": null,
      "source_archive_resolver": "",
      "source_archive_cached": false,
      "source_archive_resolved_at": ""
    },
    {
      "purl": "pkg:pypi/obscure-package@0.1.0",
      "repository_url": null,
      "warnings": ["No resolver found a repository URL"],
      "resolver": "",
      "found_by": "",
      "resolved_at": "",
      "error": null,
      "source_archive_url": null,
      "source_archive_commit_url": null,
      "source_archive_commit_sha": null,
      "source_archive_match": null,
      "source_archive_reason": null,
      "source_archive_ref": null,
      "source_archive_ref_type": null,
      "source_archive_matched_version": null,
      "source_archive_resolver": "",
      "source_archive_cached": false,
      "source_archive_resolved_at": ""
    }
  ]
}
```

Each row is one of:
- **Resolved** — `repository_url` set, `error` is `null`.
- **Unresolved** — `repository_url` is `null`, `error` is `null`, warnings explain why.
- **Error** — `error` contains an error code (`invalid_purl`, `upstream_error`), `repository_url` is `null`. A single invalid PURL does not fail the whole request.

With `find_source_archive: false`, every `source_archive_*` field is `null`, `""`, or `false` as shown.

#### Success Response (200) — source archive mode

Request:

```json
{
  "purls": ["pkg:github/ClickHouse/ClickHouse@23.8.16.40"],
  "find_source_archive": true,
  "force_refresh": false
}
```

Row for that PURL:

```json
{
  "purl": "pkg:github/ClickHouse/ClickHouse@23.8.16.40",
  "repository_url": "https://github.com/ClickHouse/ClickHouse",
  "warnings": ["Multiple exact tags matched; chose 'v23.8.16.40-lts'"],
  "resolver": "purl2repo",
  "found_by": "resolver",
  "resolved_at": "2026-11-17T12:00:00Z",
  "error": null,
  "source_archive_url": "https://github.com/ClickHouse/ClickHouse/archive/refs/tags/v23.8.16.40-lts.tar.gz",
  "source_archive_commit_url": "https://github.com/ClickHouse/ClickHouse/archive/e143a9039ba36ad0c25f2ed85503f36e88f61063.tar.gz",
  "source_archive_commit_sha": "e143a9039ba36ad0c25f2ed85503f36e88f61063",
  "source_archive_match": "exact",
  "source_archive_reason": null,
  "source_archive_ref": "v23.8.16.40-lts",
  "source_archive_ref_type": "tag",
  "source_archive_matched_version": "23.8.16.40",
  "source_archive_resolver": "git-tags",
  "source_archive_cached": false,
  "source_archive_resolved_at": "2026-11-17T12:00:00Z"
}
```

- `source_archive_url`: main tag archive URL; `null` for `repository_only`, `not_found`, and `no_version`.
- `source_archive_match`: one of `exact`, `near`, `repository_only`, `not_found`, `no_version`.
- `source_archive_reason`: stable reason code, `null` for `exact`/`near`. Precedence: `no_version`, `non_numeric_version`, `no_repository`, `unsupported_host`, `git_error`, `archive_check_failed`, `no_matching_tag`, `internal_error`.
- `source_archive_ref`: matched tag name; `null` when no tag was selected.
- `source_archive_ref_type`: `"tag"` when a tag was matched, otherwise `null`.
- `source_archive_matched_version`: numeric version of the matched tag; differs from the PURL version for `near`.
- `source_archive_commit_url` / `source_archive_commit_sha`: commit archive URL and its 40-hex path segment, present when `git ls-remote` yielded a SHA for the matched tag.
- `source_archive_resolver`: `"git-tags"` for archive results.
- `source_archive_cached`: `true` when the row came from `purl_source_archives` without a git/HEAD call.
- `source_archive_resolved_at`: time the archive result was stored or computed.

For the API-only outcomes `no_version` and `non_numeric_version`, `source_archive_resolver` and `source_archive_resolved_at` are empty strings (`""`), because these results are computed per request and never stored.

Transient outcomes `git_error`, `archive_check_failed`, and `internal_error` are returned per row but are not stored in `purl_source_archives`. `internal_error` is a per-row status: when a repository URL exists it is returned as `source_archive_match: "repository_only"`, otherwise as `source_archive_match: "not_found"`. No malformed row can abort the batch or turn the request into a 5xx; unexpected failures inside archive enrichment produce per-row `internal_error` results.

Rows with a per-row `error` keep all `source_archive_*` fields at their null/empty defaults. Archive lookup failures are per-row statuses and never change the HTTP status of the request. Cached archive rows are returned with an empty archive portion of `warnings`, because archive warnings are not persisted.

#### Error Response (400) — too many PURLs

```json
{
  "error": "batch_too_large",
  "detail": "Maximum 100 PURLs per request"
}
```

#### Error Response (503) — network unavailable

```json
{
  "error": "network_unavailable"
}
```

#### Validation Error (422) — request body invalid

Standard FastAPI/Pydantic 422 response with field-level validation details (e.g. empty `purls` list).

### `GET /health`

Simple health check for monitoring and container orchestration.

#### Response (200)

```json
{
  "status": "ok"
}
```

The health response is unchanged; it is still the endpoint used by the Docker `HEALTHCHECK`.

### `GET /api/v1/version`

Return the application version and the build metadata of the running image. Public like `/health`; no authentication.

#### Response (200)

```json
{
  "version": "1.0.0",
  "git_sha": "abc1234...",
  "build_date": "2026-12-07T14:30:00Z"
}
```

- `version`: string — `[project] version` from `pyproject.toml`; `1.0.0` is the baseline. The path is resolved from the src-layout parent, else the process CWD (`/app` in the image), else installed distribution metadata. Falls back to installed metadata only if the file is absent, unreadable, unparsable, or missing `[project] version`.
- `git_sha`: string|null — full `SBOM_GIT_SHA` build value; `null` when the build did not set it (for example a manual `docker compose up --build`).
- `build_date`: string|null — `SBOM_BUILD_DATE` build value (UTC ISO-8601 with `Z`); `null` when unset.

Build metadata is injected at image build time by `scripts/update.sh` → `docker-compose.yml` `build.args` → Dockerfile `ARG`/`ENV`. Missing metadata is not an error: the fields are `null` and the request still returns `200`.

### `GET /`

Serve the Vue 3 SPA (home page).

#### Response (200)

Content-Type: `text/html`. Returns `index.html` from the built SPA (`frontend/dist/`). Vue Router handles client-side routing — all SPA routes (`/`, `/purl-resolver`, `/sbom-updater`, `/fix-sbom`, `/db-admin`, `/settings`, `/images-list-converter`, `/logs`) return the same `index.html`; the router mounts the corresponding view component. API routes are registered before the SPA mount and take priority.

---

### `GET /sbom-updater`

Serve the SBOM-updater web UI page (Vue SPA route).

#### Response (200)

Content-Type: `text/html`. Returns `index.html` (SPA fallback). Vue Router mounts `SbomUpdater.vue` with file upload (drag-and-drop), enrichment options, ignore patterns editor, results display, and download button.

---

### `GET /fix-sbom`

Serve the Fix SBOM web UI page (Vue SPA route).

#### Response (200)

Content-Type: `text/html`. Returns `index.html` (SPA fallback). Vue Router mounts `SbomFixer.vue` with file upload, fix options in four sections (basic fixes, `components[]` edits with an inline provided_by pattern editor, component license edits with an inline pattern editor, and optional-fields whitelist, the latter with its own analysis controls), master checkboxes for the basic, `components[]`, and license sections, save/reset options controls, status card, statistics and issues spoilers, and fixed-SBOM download.

---

### `POST /api/v1/sbom/fix`

Apply the selected normalization rules to a CycloneDX SBOM file. The operation is synchronous and requires no database or background queue.

#### Request

`multipart/form-data`:

- `file` — required CycloneDX JSON file. Maximum size: `sbom_settings.max_file_size` (environment `SBOM_MAX_FILE_SIZE`, default 200 MB).
- `options` — optional JSON string containing an `SbomFixOptions` object. When omitted, the built-in defaults are used (all static rules enabled except the opt-in `components.remove_leaf_missing_purl`, `components.remove_leaf_invalid_purl`, `components.remove_leaf_missing_version`, `components.fill_missing_gost_properties`, and the three `licenses.*` rules; `components.lowercase_purl: true` with `components.purl_case_mode: "sbom_checker"`; `components.add_provided_by: true` with one Astra row in `components.provided_by_patterns`; `spec_version: "1.7"`, `manufacturer: "Positive Technologies"`, `licenses.add_patterns: []`, `optional_fields.keep` = the 10 default paths). The endpoint does not read the saved options file; the page always sends the current set explicitly. Unknown keys, including the former nested `root`, `metadata`, and `metadata.component` option objects and the former per-object `reorder` flags, are ignored by Pydantic; no migration is performed. In particular, a legacy saved `reorder: false` and other nested legacy keys are ignored, so the flat default `true` applies. An absent `licenses` block is completed by Pydantic field defaults; the three `components.remove_leaf_*` keys default to `false` when absent, so an old options file without them loads with the leaf-removal rules disabled; an absent `components.lowercase_purl` / `components.purl_case_mode` pair loads with the rule enabled and the `sbom_checker` mode; `add_patterns` entries whose `field` or `pattern` is empty after trimming are ignored by the rules.
- `remove_fields` — optional JSON string holding an array of path strings (e.g. `["root.dependencies", "components[].hashes"]`). Absent means an empty list. It is not persisted; the selection is per-request and derived from the analysis result. Non-list values or invalid JSON → `400 invalid_remove_fields`; strings outside the path grammar, list-1 paths, and list-2 (`keep`) paths are ignored silently.

```json
{
  "reorder": true,
  "set_spec_version": true,
  "spec_version": "1.7",
  "increment_version": true,
  "add_timestamp": true,
  "add_manufacturer": true,
  "manufacturer": "Positive Technologies",
  "components": {
    "remove_leaf_missing_purl": false,
    "remove_leaf_invalid_purl": false,
    "remove_leaf_missing_version": false,
    "lowercase_purl": true,
    "purl_case_mode": "sbom_checker",
    "filter_external_references": true,
    "filter_properties": true,
    "fill_missing_gost_properties": false,
    "add_provided_by": true,
    "provided_by_patterns": [
      {
        "field": "purl",
        "pattern": "pkg:deb/astra",
        "provided_by": "Операционная система специального назначения \"Astra Linux Special Edition\""
      }
    ]
  },
  "licenses": {
    "filter_non_proprietary": false,
    "add_proprietary": false,
    "remove_proprietary_source_references": false,
    "add_patterns": [
      { "field": "name", "pattern": "vendor-lib" }
    ]
  },
  "optional_fields": {
    "keep": ["metadata.tools", "metadata.component.purl", "components[].group", "..."]
  }
}
```

`spec_version` must match `^\d+\.\d+$`; `manufacturer` is trimmed and must be a non-empty string. `licenses.add_patterns` is a list of `{field, pattern}` objects; entries with a blank field or pattern are ignored when the rules run. `components.provided_by_patterns` is a list of `{field, pattern, provided_by}` objects; rows with any blank value after trimming are ignored when the rule runs, and an empty list is valid and yields `count: 0`. `components.purl_case_mode` accepts only `"sbom_checker"` or `"purl_spec"`; any other value fails Pydantic validation and yields `400 invalid_options`. A value of the wrong type for `add_patterns` or `provided_by_patterns`, or a non-string `field`/`pattern`/`provided_by` value, fails Pydantic validation and yields `400 invalid_options`.

#### Success Response (200)

```json
{
  "changed": true,
  "fixed_sbom": { "bomFormat": "CycloneDX", "specVersion": "1.7", "...": "..." },
  "stats": [
    { "rule_id": "reorder", "count": 3 },
    "...",
    { "rule_id": "optional_fields.remove", "field": "components[].hashes", "count": 3 }
  ],
  "issues": [
    {
      "code": "component.missing_gost_properties",
      "path": "$.components[0]",
      "component": "openssl",
      "details": { "missing": ["GOST:security_function"] }
    }
  ]
}
```

- `changed` — `true` when at least one enabled rule reported a non-zero count.
- `fixed_sbom` — the full fixed document; always returned, even when nothing changed.
- `stats` — every enabled static rule in canonical order (including `count: 0`), followed by one `optional_fields.remove` row per accepted removal path. `field` is present only on removal rows.
- `issues` — defects remaining in the final document; empty array when none remain.

#### Error Response (400) — invalid JSON

```json
{ "error": "invalid_json" }
```

#### Error Response (400) — invalid SBOM

```json
{ "error": "invalid_sbom", "detail": "..." }
```

#### Error Response (400) — invalid options

```json
{ "error": "invalid_options", "detail": "..." }
```

#### Error Response (400) — invalid remove fields

```json
{ "error": "invalid_remove_fields" }
```

Returned when `remove_fields` is present but is not valid JSON or not an array of strings.

#### Error Response (413) — file too large

```json
{ "error": "file_too_large", "max_size_mb": 200 }
```

#### Validation Error (422) — missing file field

Standard FastAPI/Pydantic 422 response.

---

### `GET /api/v1/sbom/fix/field-catalog`

Return the read-only FSTEC field reference (list 1) and the default "not recommended to remove" paths (list 2 defaults).

#### Response (200)

```json
{
  "fstec_fields": [
    { "path": "root.bomFormat", "status": "mandatory" },
    { "path": "root.serialNumber", "status": "optional" },
    { "path": "components[].externalReferences[].hashes", "status": "optional",
      "condition_key": "sourceDistributionHashes" }
  ],
  "default_keep": ["metadata.tools", "metadata.component.purl", "components[].group", "..."]
}
```

- `fstec_fields` — 29 entries; each has `path` and `status` (`mandatory`/`optional`); `condition_key` is present only for conditionally-required fields (`componentsPresent`, `sourceDistributionHashes`).
- `default_keep` — the 10 default list-2 paths. This is the single source of truth for "Reset defaults" on the page.

---

### `POST /api/v1/sbom/fix/analyze`

Analyze a CycloneDX SBOM file and return the compact inventory of present fields with their status and occurrence counts. The document is not modified.

#### Request

`multipart/form-data`:

- `file` — required CycloneDX JSON file (same size/format validation as `/fix`).

#### Success Response (200)

```json
{
  "fields": [
    { "path": "root.version", "status": "mandatory", "count": 1 },
    { "path": "components[].scope", "status": "additional", "count": 21931 }
  ]
}
```

- `fields` — direct keys of the root, `metadata`, `metadata.component`, and the root `components` tree (recursively), sorted canonically. `status` is `mandatory`/`optional` for list-1 paths and `additional` otherwise. `count` is 1 for object keys and the number of matching component objects for `components[]` paths.

#### Error Responses

Same as `/fix` for input validation: `413 file_too_large`, `400 invalid_json`, `400 invalid_sbom`; `422` when `file` is missing.

---

### `GET /api/v1/sbom/fix/options`

Return the saved default fix options.

#### Response (200)

```json
{ "options": { "reorder": true, "set_spec_version": true, "spec_version": "1.7", "increment_version": true, "add_timestamp": true, "add_manufacturer": true, "manufacturer": "Positive Technologies", "components": { "remove_leaf_missing_purl": false, "remove_leaf_invalid_purl": false, "remove_leaf_missing_version": false, "lowercase_purl": true, "purl_case_mode": "sbom_checker", "filter_external_references": true, "filter_properties": true, "fill_missing_gost_properties": false, "add_provided_by": true, "provided_by_patterns": [{ "field": "purl", "pattern": "pkg:deb/astra", "provided_by": "..." }] }, "licenses": { "filter_non_proprietary": false, "add_proprietary": false, "remove_proprietary_source_references": false, "add_patterns": [{ "field": "name", "pattern": "vendor-lib" }] }, "optional_fields": { "keep": ["..."] } } }
```

Returns `200` with built-in defaults when the options file does not exist or is corrupt; corrupt files are logged as a warning. The response includes `optional_fields.keep`, the `licenses` block, `components.add_provided_by` / `components.provided_by_patterns`, and `components.lowercase_purl` / `components.purl_case_mode`. An options file written by an earlier version has no `licenses` block, no `components.remove_leaf_*` keys, and no PURL-case keys; it loads with all three `licenses.*` flags `false`, an empty `add_patterns`, the three leaf-removal flags `false`, `lowercase_purl: true`, and `purl_case_mode: "sbom_checker"`. An options file without `components.add_provided_by` and `components.provided_by_patterns` loads with `add_provided_by: true` and the Astra default row; an explicitly saved empty `provided_by_patterns` list stays empty.

---

### `POST /api/v1/sbom/fix/options`

Persist the fix options for future visits.

#### Request

```json
{ "options": { "reorder": true, "set_spec_version": true, "spec_version": "1.7", "increment_version": true, "add_timestamp": true, "add_manufacturer": true, "manufacturer": "Positive Technologies", "components": { "remove_leaf_missing_purl": false, "remove_leaf_invalid_purl": false, "remove_leaf_missing_version": false, "lowercase_purl": true, "purl_case_mode": "sbom_checker", "filter_external_references": true, "filter_properties": true, "fill_missing_gost_properties": false, "add_provided_by": true, "provided_by_patterns": [{ "field": "purl", "pattern": "pkg:deb/astra", "provided_by": "..." }] }, "licenses": { "filter_non_proprietary": false, "add_proprietary": false, "remove_proprietary_source_references": false, "add_patterns": [{ "field": "name", "pattern": "vendor-lib" }] }, "optional_fields": { "keep": ["metadata.tools", "components[].group"] } } }
```

#### Success Response (200)

```json
{ "status": "saved" }
```

#### Error Response (400) — invalid options

```json
{ "error": "invalid_options", "detail": "..." }
```

Returned for malformed JSON, a missing `options` key, or Pydantic validation failure. When `optional_fields.keep` is a list, it is validated strictly before model validation: any non-empty entry outside the path grammar or equal to a list-1 path yields `400 invalid_options` whose `detail` names the offending entries. (In `/fix` and on settings load, invalid `keep` entries are dropped tolerantly without error.) A `licenses.add_patterns` value that is not a list of objects, or an element whose `field` or `pattern` is not a string, fails model validation and yields `400 invalid_options` through the same path; an object element may omit either key (it defaults to an empty string) and entries with blank `field` or `pattern` are ignored by the rules. A `components.provided_by_patterns` value of the wrong type, or an element whose `field`, `pattern`, or `provided_by` is not a string, fails validation the same way; an element may omit any key (defaulting to an empty string), rows with any blank value are ignored by the rule, and an explicitly saved empty list remains empty. A `components.purl_case_mode` outside `"sbom_checker"`/`"purl_spec"` fails model validation and yields `400 invalid_options`. An options file without the two PURL-case keys loads with `lowercase_purl: true` and `purl_case_mode: "sbom_checker"`.

#### Error Response (500) — save failed

```json
{ "error": "options_save_failed" }
```

---

### `GET /api/v1/db/purls`

List PURLs with pagination, filtering, and sorting.

Query parameters: `page`, `page_size`, `search`, `resolver`, `date_from`, `date_to`, `sort_by`, `sort_order`.

Response (200):
```json
{
  "rows": [{ "purl": "...", "repository_url": "...", ... }],
  "total": 1234,
  "page": 1,
  "page_size": 50
}
```

### `PATCH /api/v1/db/purls/{purl:path}`

Edit a PURL row. Body: `{ "purl": "...", "repository_url": "..." }` (both optional; when `repository_url` is omitted, the existing value is preserved).

Response (200): `{ "ok": true }`
Response (404): `{ "error": "purl_not_found" }`

### `DELETE /api/v1/db/purls`

Bulk delete. Body: `{ "purls": ["...", "..."] }`.

Response (200): `{ "deleted": N }`

### `GET /api/v1/db/resolvers`

List distinct resolver names from the `resolved_purls` table. Used to dynamically populate the resolver filter dropdown in the DB Admin page.

#### Response (200)

```
["ecosyste.ms", "import-csv", "libraries.io", "purl2repo"]
```

Flat JSON array of strings, sorted alphabetically.

---

### `POST /api/v1/db/import`

Import CSV. Multipart: `file` (CSV) + `strategy` (`"upsert"` or `"skip_existing"`).

CSV format: comma (`,`) delimiter, UTF-8 encoding (BOM handled automatically). First row must contain headers. Required columns: `purl`, `repository_url`. Optional: `resolver` (default: `"import-csv"` when absent), `resolved_at`. Values containing commas must be quoted per RFC 4180.

Response (200): `{ "imported": N, "skipped": N, "errors": [...] }`
Response (400): `{ "error": "invalid_csv" }` (missing columns, wrong format)

### `POST /api/v1/db/export`

Export selected PURLs as CSV. Accepts a list of PURLs to export; returns a comma-delimited CSV file.

#### Request

```json
{
  "purls": ["pkg:pypi/requests", "pkg:npm/express"]
}
```

#### Response

`Content-Type: text/csv`, `Content-Disposition: attachment; filename="purls_export.csv"`

CSV format: comma (`,`) delimiter, UTF-8 encoding. Four columns exported: `purl`, `repository_url`, `resolver`, `resolved_at`. Non-existing PURLs are silently skipped.

### `GET /db-admin`

Serve the database admin page (Vue SPA route).

Response (200): `Content-Type: text/html`. Returns `index.html` (SPA fallback). Vue Router mounts `DatabaseAdmin.vue` with filterable/sortable table, inline editing, CSV import, CSV export of selected rows, and bulk delete.

---

### `GET /settings`

Serve the settings page (Vue SPA route).

Response (200): `Content-Type: text/html`. Returns `index.html` (SPA fallback). Vue Router mounts `Settings.vue` with URL validation, retry config, log level, GitHub token, APK resolver, ecosyste.ms, and Libraries.io settings cards.

---

### `GET /images-list-converter`

Serve the Images List Converter web UI page (Vue SPA route).

Response (200): `Content-Type: text/html`. Returns `index.html` (SPA fallback). Vue Router mounts `ImagesListConverter.vue` with file upload (drag-and-drop), conversion status card, images table with completeness flags, and download button.

---

### `GET /logs`

Serve the Logs web UI page (Vue SPA route).

Response (200): `Content-Type: text/html`. Returns `index.html` (SPA fallback). Vue Router mounts `Logs.vue` with a live application log stream, minimum-level/logger/job-id filters, search, pause/resume, autoscroll, UTC/local time, clear, and copy.

---

### `GET /api/v1/settings`

Return current application settings.

#### Response (200)

```json
{
  "validate_db_urls": false,
  "validate_sbom_refs": false,
  "sbom_multiple_vcs_behavior": "keep-first",
  "url_validation_timeout": 5,
  "revalidation_cooldown_hours": 24,
  "retry_max_attempts": 3,
  "retry_base_cooldown_seconds": 5.0,
  "log_level": "INFO",
  "librariesio_enabled": false,
  "depsdev_enabled": true,
  "apk_resolver_enabled": true,
  "ecosystems_enabled": true,
  "ecosystems_max_requests_per_second": 2.0,
  "batch_semaphore_limit": 10,
  "batch_max_items": 100,
  "connectivity_url": "https://github.com",
  "connectivity_timeout": 2,
  "json_indent": 4,
  "job_ttl_hours": 24,
  "llm_resolver_enabled": false,
  "llm_resolver_base_url": null,
  "llm_resolver_model": null,
  "llm_resolver_attempts_count": 2,
  "llm_resolver_timeout": 60.0,
  "llm_resolver_max_tool_rounds": 3,
  "source_archive_timeout": 30.0,
  "source_archive_concurrency": 5,
  "token_set": {
    "librariesio_api_key": false,
    "ecosystems_api_key": false,
    "llm_resolver_api_key": false
  }
}
```

- `validate_db_urls`: boolean — enable URL validation for cached repository URLs (default: `false`)
- `validate_sbom_refs`: boolean — enable URL validation for existing VCS references in SBOM files (default: `false`)
- `sbom_multiple_vcs_behavior`: string — behavior when SBOM component has multiple VCS references (`"keep-first"` or `"keep-all"`; default: `"keep-first"`)
- `url_validation_timeout`: integer — timeout in seconds for HEAD and git ls-remote checks (1–60, default: `5`)
- `revalidation_cooldown_hours`: integer — cooldown in hours before cached entries are re-validated (0–720, default: `24`; `0` disables cooldown)
- `librariesio_enabled`: boolean — whether the libraries.io resolver is active
- `depsdev_enabled`: boolean — whether the deps.dev resolver is active (default: `true`)
- `apk_resolver_enabled`: boolean — whether the APK resolver (Alpine Linux) is active as a fallback (default: `true`)
- `ecosystems_enabled`: boolean — whether the ecosyste.ms resolver is active (default: `true`)
- `ecosystems_max_requests_per_second`: float — rate limit for ecosyste.ms API requests (0.1–100, default: `2.0`)
- `retry_max_attempts`: integer — maximum HTTP retry attempts for fallback resolvers (1–10, default: `3`)
- `retry_base_cooldown_seconds`: float — base wait between retries in seconds (0.5–120, default: `5.0`)
- `log_level`: string — application log level (`DEBUG`, `INFO`, `WARNING`, `ERROR`, `CRITICAL`; default: `"INFO"`)
- `batch_semaphore_limit`: integer — maximum number of concurrent resolution requests in batch mode (1–100, default: `10`)
- `batch_max_items`: integer — maximum PURLs per batch request (1–1000, default: `100`)
- `connectivity_url`: string — URL used for connectivity probes (default: `"https://github.com"`)
- `connectivity_timeout`: integer — timeout in seconds for connectivity probes (1–30, default: `2`)
- `job_ttl_hours`: integer — time-to-live in hours for async job records (1–720, default: `24`)
- `llm_resolver_enabled`: boolean — whether the LLM resolver is active (default: `false`)
- `llm_resolver_base_url`: string|null — OpenAI-compatible API base URL
- `llm_resolver_model`: string|null — LLM model name
- `llm_resolver_attempts_count`: integer — attempts per PURL (1–10, default: `2`)
- `llm_resolver_timeout`: number — request timeout in seconds (1–600, default: `60`)
- `llm_resolver_max_tool_rounds`: integer — maximum tool-calling rounds per LLM attempt (1–10, default: `3`)
- `source_archive_timeout`: number — timeout in seconds for `git ls-remote` and the archive HEAD check (1–300, default: `30.0`)
- `source_archive_concurrency`: integer — maximum concurrent source archive lookups per batch request (1–50, default: `5`)
- `token_set.librariesio_api_key`: boolean — whether an API key is configured
- `token_set.ecosystems_api_key`: boolean — whether an ecosyste.ms API key is configured
- `token_set.llm_resolver_api_key`: boolean — whether an LLM API key is configured
- `json_indent`: integer — number of spaces for JSON indentation in downloaded files (`1`, `2`, or `4`; default: `4`)

---

### `PATCH /api/v1/settings`

Partially update application settings.

#### Request

```json
{
  "validate_db_urls": true,
  "url_validation_timeout": 10
}
```

All fields optional. Only provided fields are updated.

- `validate_db_urls`: optional bool — enable/disable URL validation for cached repository URLs.
- `validate_sbom_refs`: optional bool — enable/disable URL validation for existing VCS references in SBOM files.
- `sbom_multiple_vcs_behavior`: optional string — behavior when SBOM component has multiple VCS references (`"keep-first"` or `"keep-all"`).
- `url_validation_timeout`: optional int — timeout in seconds for HEAD and git ls-remote checks (1–60).
- `revalidation_cooldown_hours`: optional int — cooldown in hours before cached entries are re-validated (0–720, 0 disables cooldown).
- `librariesio_enabled`: optional bool — enable/disable the libraries.io resolver.
- `librariesio_api_key`: optional string|null — libraries.io API key. Set to `null` to clear the key. Empty string is ignored. Non-empty values are validated via the libraries.io API and rejected with `400 invalid_token` if invalid.
- `depsdev_enabled`: optional bool — enable/disable the deps.dev resolver.
- `ecosystems_enabled`: optional bool — enable/disable the ecosyste.ms resolver.
- `apk_resolver_enabled`: optional bool — enable/disable the APK resolver (Alpine Linux) as a fallback.
- `ecosystems_api_key`: optional string|null — ecosyste.ms API key (for higher rate limits). Set to `null` to clear the key. Empty string is ignored.
- `ecosystems_max_requests_per_second`: optional float — rate limit for ecosyste.ms API requests (0.1–100).
- `retry_max_attempts`: optional int — maximum HTTP retry attempts for fallback resolvers (1–10).
- `retry_base_cooldown_seconds`: optional float — base wait between retries in seconds (0.5–120).
- `log_level`: optional string — application log level (`DEBUG`, `INFO`, `WARNING`, `ERROR`, `CRITICAL`).
- `batch_semaphore_limit`: optional int — maximum concurrent resolution requests in batch mode (1–100).
- `batch_max_items`: optional int — maximum PURLs per batch request (1–1000).
- `job_ttl_hours`: optional int — time-to-live for async job records in hours (1–720).
- `connectivity_url`: optional string — URL for connectivity probes.
- `connectivity_timeout`: optional int — timeout in seconds for connectivity probes (1–30).
- `json_indent`: optional int — number of spaces for JSON indentation in downloaded files (`1`, `2`, or `4`).
- `llm_resolver_enabled`: optional bool — enable/disable the LLM resolver (always last in the chain).
- `llm_resolver_base_url`: optional string — OpenAI-compatible API base URL (`^https?://`).
- `llm_resolver_api_key`: optional string|null — LLM API key. Set to `null` to clear the key.
- `llm_resolver_model`: optional string — LLM model name.
- `llm_resolver_attempts_count`: optional int — attempts per PURL (1–10).
- `llm_resolver_timeout`: optional float — LLM request timeout in seconds (1–600).
- `llm_resolver_max_tool_rounds`: optional int — maximum tool-calling rounds per LLM attempt (1–10).
- `source_archive_timeout`: optional float — timeout in seconds for `git ls-remote` and the archive HEAD check (1–300).
- `source_archive_concurrency`: optional int — maximum concurrent source archive lookups per batch request (1–50).

#### Response (200)

Returns the full updated settings object (same format as `GET /api/v1/settings`).

#### Error Response (400) — invalid token

```json
{
  "error": "invalid_token"
}
```

---

### `POST /api/v1/settings/clear-validation-cache`

Clear the in-memory URL validation cache, forcing re-validation on the next URL check.

#### Response (200)

```json
{ "status": "ok" }
```

---

### `GET /api/v1/logs/history`

Return a filtered snapshot of the in-process log buffer of the current process.

#### Query Parameters

- `limit`: integer 1–2000, default `200`; number of most recent matching entries returned.
- `level`: optional minimum level `DEBUG`, `INFO`, `WARNING`, `ERROR`, or `CRITICAL`. An entry at the selected level or above is included.
- `logger`: optional case-insensitive substring of the shortened logger name.
- `job_id`: optional case-insensitive substring of the job id.
- `q`: optional case-insensitive substring searched in `message` and `exc_text`.

Invalid `level` values and out-of-range `limit` values produce the standard FastAPI 422 validation response.

#### Response (200)

```json
{
  "session_id": "3f2a9c1d4b6e8f0a",
  "pid": 1,
  "started_at": "2026-11-30T09:57:30.000Z",
  "buffer_size": 2000,
  "oldest_seq": 1,
  "latest_seq": 483,
  "entries": [
    {
      "seq": 482,
      "timestamp": "2026-11-30T09:57:32.123Z",
      "level": "INFO",
      "logger": "service",
      "job_id": null,
      "message": "Resolved 2 PURLs",
      "exc_text": null,
      "pid": 1
    }
  ]
}
```

- `entries` are in chronological order and contain the newest `limit` records that match the filters; the list is empty when nothing matches.
- `session_id` is a random hex identifier created with the buffer; `pid` is the process id.
- `started_at` is the buffer creation time in UTC ISO-8601 with milliseconds and `Z`.
- `buffer_size` is the buffer capacity (2000 entries), not the current entry count.
- `oldest_seq` and `latest_seq` are the sequence bounds of the current buffer contents and are `null` when the buffer is empty.
- `seq` starts at 1 and is continuous within a process; `levelno` is internal and is not serialized.

#### Error Response (503) — log buffer unavailable

Returned when the application lifespan has not initialized the buffer.

```json
{ "error": "logs_unavailable" }
```

---

### `GET /api/v1/logs/stream`

Stream log entries as Server-Sent Events.

#### Query Parameters

- `initial`: integer 0–2000, default `200`; number of buffered entries replayed when the request has no usable resume token. `initial=0` disables the backlog.
- `after`: optional resume token in the form `<session_id>:<seq>`.

The `Last-Event-ID` request header takes priority over `after`, and `EventSource` sends it automatically on reconnect. A missing or unparseable token is treated as no token.

#### Response (200)

`Content-Type: text/event-stream`, `Cache-Control: no-cache`, `X-Accel-Buffering: no`. If the buffer is not initialized, the endpoint returns `503 {"error": "logs_unavailable"}` as JSON instead of an event stream.

Events:

- `hello`: buffer metadata (`session_id`, `pid`, `started_at`, `buffer_size`, `oldest_seq`, `latest_seq`), always sent first.
- `log`: one log entry with the same fields as in the history response; the SSE `id:` field is `<session_id>:<seq>`.
- `reset`: history continuity is broken. Data contains `reason` (`buffer_overflow` or `new_session`) plus the current buffer metadata (`session_id`, `pid`, `started_at`, `buffer_size`, `oldest_seq`, `latest_seq`); sent before the replayed entries.
- `dropped`: `{"count": N}` — how many events the slow subscriber lost. The subscriber queue holds 500 events and evicts the oldest on overflow.
- `: keep-alive` comment every 15 seconds.

The session prefix in the `id:` token prevents an old `Last-Event-ID` from being accepted as a continuation after a process restart.

Resume rules:

- No usable token: `hello`, the newest `initial` buffered entries, then live entries.
- Token of the current session with `after` inside the buffer: `hello`, entries with `seq > after`, then live entries.
- `after == oldest_seq - 1`: continuous; no `reset` is sent because the buffer starts immediately after the last known client record.
- `after < oldest_seq - 1`: history gap; `hello`, `reset` with `reason: "buffer_overflow"`, the whole current buffer, then live entries.
- `after >= latest_seq`: `hello`, then live entries without a backlog.
- Token from another session: `hello`, `reset` with `reason: "new_session"`, the whole current buffer, then live entries. The client clears its timeline and deduplication state on a new `session_id` and on `reset`.
- Empty buffer with no token or a current-session token: `hello` with `oldest_seq = latest_seq = null`, then live entries; no `reset` is sent because nothing is missing. A token from another session still produces `reset` with `reason: "new_session"` even when the current buffer is empty, because the token names a different session.
- Client disconnect or response cancellation unsubscribes the generator in `finally`.

Lifecycle and scope:

- The buffer and capture handler are created at FastAPI lifespan startup and removed at shutdown. Records emitted before the handler is installed (module import and the earliest lifespan steps) are not captured.
- The buffer is in-process and bounded to 2000 entries; overflow drops the oldest entries while `seq` keeps increasing.
- The service is expected to run as a single uvicorn process. Each process has its own buffer, so a multi-worker deployment would stream only the records of the worker that accepted the connection.
- History does not survive a process restart: a new process starts a new `session_id` and an empty buffer. Persistent file history is out of scope.
- Only records from the sbom-helper app process are captured; `db` and `searxng` keep their own logs and are not part of this API before session C.
- There is no authentication, matching the rest of the internal API. `/api/v1/logs/*` must not be exposed outside the trusted network.
- The logs endpoints and the `purl_resolver.routes.logs` logger are excluded from capture to avoid recursion and feedback storms.

---

### `POST /api/v1/jobs/sbom-enrich`

Asynchronously enrich a CycloneDX SBOM file via a background job. Accepts the same parameters as `POST /api/v1/resolve/sbom` but returns immediately with a job ID instead of blocking.

#### Request

`multipart/form-data` with field `file` containing a CycloneDX JSON file.

- Maximum file size: 200 MB (configurable via `SBOM_MAX_FILE_SIZE`)
- File must be valid JSON with `bomFormat: "CycloneDX"`
- Optional field `remove_unresolved_no_subcomponents` (boolean, default: `false`)
- Optional field `ignore_patterns` (JSON string, default: `null`) — JSON array of `{"field": "...", "pattern": "..."}` objects

#### Success Response (202)

```json
{
  "job_id": "a1b2c3d4-...",
  "status": "queued"
}
```

#### Error Response (400) — invalid JSON

```json
{ "error": "invalid_json" }
```

#### Error Response (413) — file too large

```json
{
  "error": "file_too_large",
  "max_size_mb": 200
}
```

#### Error Response (503) — job queue unavailable

```json
{
  "error": "job_queue_unavailable"
}
```

---

### `GET /api/v1/jobs`

List background enrichment jobs.

#### Query Parameters

- `limit`: integer, max results (default: `20`)
- `offset`: integer, pagination offset (default: `0`)

#### Response (200)

```json
{
  "jobs": [
    {
      "job_id": "a1b2c3d4-...",
      "type": "sbom-enrich",
      "status": "queued",
      "progress_current": 0,
      "progress_total": 0,
      "input_filename": "sbom.json",
      "summary": null,
      "error_message": null,
      "created_at": "2026-07-11T12:00:00Z",
      "started_at": null,
      "finished_at": null
    }
  ]
}
```

---

### `GET /api/v1/jobs/{job_id}`

Get the current status and results of a background enrichment job.

#### Response (200)

```json
{
  "job_id": "a1b2c3d4-...",
  "type": "sbom-enrich",
  "status": "completed",
  "progress_current": 10,
  "progress_total": 10,
  "input_filename": "sbom.json",
  "summary": {
    "total_purls": 10,
    "found": 8,
    "not_found": 1,
    "skipped": 0,
    "removed": 1
  },
  "results": [
    {
      "purl": "pkg:pypi/certifi",
      "status": "found",
      "repository_url": "https://github.com/certifi/python-certifi"
    }
  ],
  "error_message": null,
  "created_at": "2026-07-11T12:00:00Z",
  "started_at": "2026-07-11T12:00:01Z",
  "finished_at": "2026-07-11T12:00:10Z"
}
```

- `status`: one of `queued`, `running`, `completed`, `failed`, `cancelled`
- `summary` and `results` are `null` until the job completes

#### Error Response (404)

```json
{ "error": "job_not_found" }
```

---

### `GET /api/v1/jobs/{job_id}/result`

Download the enriched SBOM file for a completed job.

#### Response (200)

Content-Type: `application/json`. Returns the enriched SBOM file.

#### Error Response (400) — result not ready

```json
{
  "error": "result_not_ready",
  "status": "running"
}
```

#### Error Response (404)

```json
{ "error": "job_not_found" }
```

#### Error Response (404) — result file missing

```json
{ "error": "result_file_not_found" }
```

---

### `POST /api/v1/jobs/{job_id}/cancel`

Request cancellation of a running job.

#### Response (200)

```json
{ "job_id": "a1b2c3d4-...", "status": "cancelled" }
```

#### Error Response (404)

```json
{ "error": "job_not_found" }
```

#### Error Response (409) — job already in terminal state

```json
{
  "error": "job_already_terminal",
  "status": "completed"
}
```

---

### `DELETE /api/v1/jobs/{job_id}`

Delete a job record and its associated result file.

#### Response (200)

```json
{ "job_id": "a1b2c3d4-...", "deleted": true }
```

#### Error Response (404)

```json
{ "error": "job_not_found" }
```

---

### `POST /api/v1/convert/images-list`

Convert a CycloneDX SBOM file into a machine-readable list of Docker container images in CycloneDX format.

#### Request

`multipart/form-data` with field `file` containing a CycloneDX JSON file.

- Maximum file size: 200 MB (configurable via `SBOM_MAX_FILE_SIZE`)
- File must be valid JSON with `bomFormat: "CycloneDX"`
- JSON is parsed and validated for required CycloneDX fields

#### Success Response (200)

```json
{
  "was_transformed": true,
  "images": [
    {
      "index": 0,
      "name": "manager",
      "version": "3.0.0",
      "description": "Веб-интерфейс управления продуктом",
      "missing_components": false,
      "missing_name": false,
      "missing_version": false,
      "missing_properties": false,
      "missing_description": false,
      "duplicates_removed": 0
    }
  ],
  "images_list": { "bomFormat": "CycloneDX", "...": "..." }
}
```

- `was_transformed` — boolean, whether the SBOM was modified (true = containers were promoted from nested levels, non-containers removed, or duplicate containers with the same `purl` were removed)
- `images` — array of ImageInfo objects with completeness flags: `missing_components` (no nested components), `missing_name` (name empty/absent), `missing_version` (version empty/absent), `missing_properties` (properties empty/absent), `duplicates_removed` (how many additional copies of this image with the same `purl` were removed)
- `index` — zero-based position of the component in `images_list.components`; stable for the response and used by the UI to merge edited descriptions
- `description` — the component's trimmed `description`, or `null` when it is absent, empty, whitespace-only, or not a string
- `missing_description` — `true` when `description` is `null`
- `images_list` — the resulting CycloneDX document with only `type=container` components at the top level, deduplicated by `purl`

These fields are additive: existing fields and their semantics are unchanged, so existing consumers are unaffected.

#### Error Response (400) — invalid JSON

```json
{
  "error": "invalid_json"
}
```

#### Error Response (400) — invalid SBOM format

```json
{
  "error": "invalid_sbom",
  "detail": "Missing required field: bomFormat"
}
```

#### Error Response (413) — file too large

```json
{
  "error": "file_too_large",
  "max_size_mb": 200
}
```

#### Validation Error (422) — missing file field

Standard FastAPI/Pydantic 422 response.

---

## Enrichment Algorithm

1. Recursively walk all `components[]` arrays (including nested `components` inside components)
2. For each component that has a `purl` AND (has no `externalReferences` OR has no `vcs`/`source-distribution` type in `externalReferences`): mark as needing enrichment
3. If `validate_existing_refs=true`: for components with `vcs`/`source-distribution` externalReferences, validate the URL via HEAD + git ls-remote; `INVALID` and `NETWORK_ERROR` results remove the ref and may trigger re-resolution (if all refs invalid, `needs_enrichment=True`); `RATE_LIMITED` leaves the component unchanged
4. For each component needing enrichment: validate and normalize the PURL explicitly via `validate()` + `normalize()`; invalid PURLs increment the `skipped` count and are excluded from resolution; valid unversioned PURLs are correctly normalized and included
5. Normalize each PURL to `scheme:type/namespace/name`; deduplicate across the entire SBOM
6. For each unique normalized PURL: call `service.resolve_purl()` (cache → resolver flow) with `resolver="import-sbom"`
7. Store pre-existing references: for components with `needs_enrichment=False`, store their PURL and VCS repository URL in the database via `store_preexisting_references()` with `resolver="import-sbom"`
8. For each component matching a resolved PURL: append `{"type": "vcs", "url": "..."}` to its `externalReferences` array; preserve all existing references
9. Increment `version` field by 1
10. If `remove_unresolved_no_subcomponents=true`: remove components from the SBOM where `needs_enrichment=True`, `has_subcomponents=False`, and PURL was not resolved; removed components are reported with `status: "removed"` and excluded from `status: "not_found"` counts

## Error Handling Rules

| Condition | HTTP Status | Error Code |
|---|---|---|
| Invalid PURL format (application-level validation) | 400 | `invalid_purl` |
| Unsupported ecosystem (resolver returns no result) | 200 | — (`repository_url: null`, `warnings` populated) |
| Valid PURL, no repository found | 200 | — (`repository_url: null`) |
| Source archive lookup: any archive reason (`no_repository`, `unsupported_host`, `git_error`, `archive_check_failed`, `no_matching_tag`, `non_numeric_version`) | 200 | — (`source_archive_match` / `source_archive_reason` per row) |
| Source archive lookup: PURL without version | 200 | — (`source_archive_match: "no_version"`, `source_archive_reason: "no_version"`) |
| Source archive lookup on a row that already has a per-row error | 200 | — (archive fields stay `null`, original row error unchanged) |
| purl2repo network/timeout error | 502 | `upstream_error` |
| Empty purl string | 422 | (Pydantic validation) |
| PURL not found on PATCH | 404 | `purl_not_found` |
| Invalid CSV (missing columns, wrong format) | 400 | `invalid_csv` |
| CSV too large | 413 | `file_too_large` |
| Invalid libraries.io API key on settings save | 400 | `invalid_token` |
| Images list conversion: invalid JSON | 400 | `invalid_json` |
| Images list conversion: invalid SBOM format | 400 | `invalid_sbom` |
| Images list conversion: file too large | 413 | `file_too_large` |
| Images list conversion: missing file field | 422 | (Pydantic validation) |
| SBOM fix: invalid JSON | 400 | `invalid_json` |
| SBOM fix: invalid SBOM format | 400 | `invalid_sbom` |
| SBOM fix: invalid or malformed options | 400 | `invalid_options` |
| SBOM fix: invalid `remove_fields` (not JSON or not a string array) | 400 | `invalid_remove_fields` |
| SBOM fix: file too large | 413 | `file_too_large` |
| SBOM fix: missing file field | 422 | (Pydantic validation) |
| SBOM fix options: save failure | 500 | `options_save_failed` |
| Network unavailable (GitHub connectivity check failed) | 503 | `network_unavailable` |
| Job queue unavailable (no PostgreSQL) | 503 | `job_queue_unavailable` |
| Job not found | 404 | `job_not_found` |
| Job result not ready | 400 | `result_not_ready` |
| Job result file missing | 404 | `result_file_not_found` |
| Job already in terminal state (cancel) | 409 | `job_already_terminal` |
| Log buffer unavailable (lifespan not initialized) | 503 | `logs_unavailable` |

## Breaking Change Checklist

- [x] Removing `message` field from all error responses (replaced by structured fields: `detail` for technical context, `max_size_mb` for file size)
- [x] Renaming `not_found` error code to `purl_not_found` on PATCH 404
- [x] Changing the type or format of a response field
- [ ] Changing HTTP status codes for existing conditions
- [ ] Adding required request fields
- [ ] Changing the endpoint URL path
- [ ] Removing or renaming error codes in error responses
