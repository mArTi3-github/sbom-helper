# Layer Architecture

## Layer Diagram

```
+---------------------------------------------------+
|  Docker Container                                  |
|  +-----------------------------+                   |
|  |     HTTP Client             |                   |
|  |  (Browser, curl, scripts)   |                   |
|  +-------------+---------------+                   |
|                |                                   |
|                | HTTP JSON / multipart              |
|                v                                   |
|  +-----------------------------+                   |
|  |     API Layer               |                   |
|  |  src/purl_resolver           |                   |
|  |  router.py (sub-routers in  |                   |
|  |  routes/ subpackage)        |                   |
|  |                             |                   |
|  |  POST /api/v1/resolve/batch |                |
|  |  GET /health               |                   |
|  |  GET /api/v1/version       |                   |
|  |  GET / (HTML page)         |                   |
|  |  GET /sbom-updater         |                   |
|  |  GET /fix-sbom             |                   |
|  |  GET /db-admin             |                   |
|  |  GET /images-list-converter |
|  |  GET /settings             |                   |
|  |  GET /logs                 |                   |
|  |  GET /api/v1/db/purls      |                   |
|  |  GET /api/v1/db/resolvers  |                   |
|  |  PATCH /api/v1/db/purls/   |                   |
|  |  DELETE /api/v1/db/purls   |                   |
|  |  POST /api/v1/db/import    |                   |
|  |  POST /api/v1/db/export    |                   |
|  |  GET /api/v1/settings      |                   |
|  |  PATCH /api/v1/settings    |                   |
|  |  GET /api/v1/logs/history  |                   |
|  |  GET /api/v1/logs/stream   |                   |
|  |  POST /api/v1/sbom/fix     |                   |
|  |  GET /api/v1/sbom/fix/     |                   |
|  |        options             |                   |
|  |  POST /api/v1/sbom/fix/    |                   |
|  |        options             |                   |
|  |  GET /api/v1/sbom/fix/     |                   |
|  |        field-catalog       |                   |
|  |  POST /api/v1/sbom/fix/    |                   |
|  |        analyze             |                   |
|  +-------------+---------------+                   |
|                |                                   |
|                | Python call                       |
|                v                                   |
|  +-----------------------------+                   |
|  |  Service Layer                |                   |
|  |  src/purl_resolver/service  |                   |
|  |                             |                   |
|  |  PurlResolutionService      |                   |
|  |    .resolve_purl()          |                   |
|  |    .resolve_batch()         |                   |
|  |    .store_preexisting_refs()|                   |
|  |                             |                   |
|  |  SourceArchiveService       |                   |
|  |  source_archive/service.py  |                   |
|  |    .lookup()                |                   |
|  |    .enrich_many()           |                   |
|  +----+--------------------+---+                   |
|       |                    |                       |
|       | Python call        | Python call           |
|       v                    v                       |
|  +----------+     +------------------+             |
|  | PURL     |     |  Storage Layer   |             |
|  | Utils    |     |  storage/        |             |
|  | Layer    |     |                  |             |
|  |          |     |  lookup()        |             |
|  | validate |     |  store()         |             |
|  | normalize|     +----+-------------+             |
|  | safe_    |          |                           |
|  | normalize|          | asyncpg                   |
|  +----------+          v                           |
|       |         +----------+                       |
|       v         |PostgreSQL|                       |
|  +-----------------------------+                   |
|  |   Resolver Layer            |                   |
|  |  resolver/                  |                   |
|  |                             |                   |
  |  |  Resolver (ABC)             |                   |
  |  |  Resolution dataclass       |                   |
  |  |  build_resolvers() factory  |                   |
  |  |  Purl2RepoResolver          |                   |
  |  |  DepsdevResolver            |                   |
  |  |  EcosystemsResolver         |                   |
  |  |  ApkResolver                |                   |
  |  |  LlmResolver (last)         |                   |
  |  |    web_search/web_fetch     |                   |
  |  |    → SearXNG (HTTP)         |                   |
  |  +----+------------------------+                   |
  |       |                                            |
  |       | Python call                                |
  |       v                                            |
  |  +-----------------------------+                   |
  |  |     Domain Layer            |                   |
  |  |  (external: purl2repo,      |                   |
  |  |   deps.dev, ecosyste.ms,    |                   |
  |  |   LLM API, SearXNG)         |                   |
  |  |  resolve(original_purl)     |                   |
  |  +-----------------------------+                   |
|                                                    |
|  +-----------------------------+                   |
|  |     URL Validator           |                   |
|  |  url_validator.py           |                   |
|  |                             |                   |
|  |  validate_url()             |                   |
|  |  ensure_connectivity()      |                   |
|  |  HEAD + multi-VCS probe    |                   |
|  |  Rate limit mitigation      |                   |
|  |  Redirect resolution        |                   |
|  |    follows 3xx, captures    |                   |
|  |    final URL, returns       |                   |
|  |    UrlValidationOutput      |                   |
|  |    with final_url field     |                   |
|  +----+------------------------+                   |
|       |                                            |
|       | diskcache                                  |
|       v                                            |
|  +-----------------------------+                   |
|  |  URL Validation Cache       |                   |
|  |  url_validation_cache.py    |                   |
|  |                             |                   |
|  |  UrlValidationCache         |                   |
|  |    .get(url, max_age)       |                   |
|  |    .put(url)                |                   |
|  |    .expire(max_age)         |                   |
|  |    .clear()                 |                   |
|  |  diskcache-based            |                   |
|  +-----------------------------+                   |
|                                                    |
|  |     Settings Store          |                   |
|  |  settings_store.py          |                   |
|  |                             |                   |
|  |  SettingsStore              |                   |
|  |  load() / save()            |                   |
|  |  JSON file persistence      |                   |
|  +-----------------------------+                   |
|                                                    |
|  +-----------------------------+                   |
|  |     Ignore Patterns Store   |                   |
|  |  ignore_patterns_store.py   |                   |
|  |                             |                   |
|  |  IgnorePatternsStore        |                   |
|  |  load() / save()            |                   |
|  |  JSON file persistence      |                   |
|  +-----------------------------+                   |
|                                                    |
|  +-----------------------------+                   |
|  |  SBOM Fix Options Store     |                   |
|  |  sbom_fix_options_store.py  |                   |
|  |                             |                   |
|  |  SbomFixOptionsStore        |                   |
|  |  load() / save()            |                   |
|  |  JSON file persistence      |                   |
|  +-----------------------------+                   |
|                                                    |
|  +-----------------------------+                   |
|  |  SBOM Enrichment Pipeline   |                   |
|  |  sbom_enrichment.py         |                   |
|  |                             |                   |
|  |  SbomEnrichmentPipeline     |                   |
|  |    .process(sbom_data)      |                   |
|  |  SbomEnrichmentResult       |                   |
|  +----+------------------------+                   |
|       |                                            |
|       | uses                                        |
|       v                                            |
|  +-----------------------------+                   |
|  |     SBOM Module             |                   |
|  |  src/purl_resolver/sbom/    |                   |
|  |                             |                   |
|  |  parser.py — CycloneDX     |                   |
|  |             validation      |                   |
|  |  collector.py — recursive   |                   |
|  |             PURL collection |                   |
|  |  enricher.py — insert VCS  |                   |
|  |             refs            |                   |
|  |  remover.py — remove       |                   |
|  |             unresolved     |                   |
|  |  reporter.py — result table|                   |
|  |  images_list_converter.py  |                   |
|  |             — container     |                   |
|  |               promotion     |                   |
|  |  fixer.py — normalization   |                   |
|  |             rules, stats,   |                   |
|  |             issue report    |                   |
|  |  optional_fields.py — FSTEC |                   |
|  |             catalog, path   |                   |
|  |             grammar,        |                   |
|  |             analysis,       |                   |
|  |             removal         |                   |
|  +-----------------------------+                   |
|                                                    |
|  +-----------------------------+                   |
|  |  DB Admin Service           |                   |
|  |  db_admin_service.py        |                   |
|  |                             |                   |
|  |  DbAdminService             |                   |
|  |    .list_purls()            |                   |
|  |    .update_purl()           |                   |
|  |    .delete_purls()          |                   |
|  |    .import_csv()            |                   |
|  |    .export_csv()            |                   |
|  |  wraps csv_io + Storage     |                   |
|  +-----------------------------+                   |
|                                                    |
|  +-----------------------------+                   |
|  |  Job Manager                |                   |
|  |  job_manager.py             |                   |
|  |  job_repository.py          |                   |
|  |                             |                   |
|  |  JobManager                 |                   |
|  |    .create_job()            |                   |
|  |    .get_job() / .list_jobs()|                   |
|  |    .cancel_job()            |                   |
|  |    .delete_job()            |                   |
|  |  JobRecord dataclass        |                   |
|  |  Async queue + workers      |                   |
|  |  PostgreSQL-backed          |                   |
|  |  TTL-based cleanup          |                   |
|  +-----------------------------+                   |
|                                                    |
|  |  src/purl_resolver/config.py|                   |
|  |                             |                   |
|  |  Pydantic Settings          |                   |
|  |  PURL2REPO_* prefix         |                   |
|  |  DB_* prefix                |                   |
|  |  SBOM_* prefix              |                   |
|  +-----------------------------+                   |
|                                                    |
|  +-----------------------------+                   |
|  |     Web UI Layer            |                   |
|  |  frontend/                  |                   |
|  |  src/views/*.vue            |                   |
|  |  src/components/*.vue       |                   |
|  |  src/api/*.ts               |                   |
|  |  src/composables/*.ts       |                   |
|  |  src/types/api.ts           |                   |
|  |  src/router/index.ts        |                   |
|  |                             |                   |
|  |  Vue 3 SPA                  |                   |
|  |  Vue Router                 |                   |
|  |  TypeScript                 |                   |
|  |  Vite build → dist/         |                   |
|  |  SPAStaticFiles mount       |                   |
|  +-----------------------------+                   |
+---------------------------------------------------+
```

## Import Rules

- **API Layer** (`router.py` includes sub-routers from `routes/resolve.py`, `routes/db_admin.py`, `routes/settings.py`, `routes/images_list.py`, `routes/ignore_patterns.py`, `routes/jobs.py`, `routes/sbom_fix.py`, `routes/logs.py`)
- **API Layer (routes/)** accesses **Service Layer** and **SBOM Enrichment Pipeline** through `request.app.state` — but not vice versa
- **API Layer (routes/logs.py)** reads the **Log Buffer** through `request.app.state.log_buffer` and imports only the Log Buffer encoding helpers; it does not import Storage or Resolver. **Log Buffer** (`log_buffer.py`) imports **Logging Layer** (`logging_config.py`) for `NoiseFilter`, `RedactingFilter`, `access_request_target`, `current_job_id`, and `redact_text`.
- **API Layer (routes/version.py)** imports the **Version Module** (`version.py`) and does not read `pyproject.toml` or the environment directly; `version.py` is a standalone stdlib-only module
- **API Layer (routes/)** imports **csv_io** module for CSV parsing/rendering
- **API Layer (routes/settings.py)** imports **Config Layer** (settings) and **Resolver Layer** for `_rebuild_resolvers()` helper (uses `resolver.factory.build_resolvers()` to reconstruct resolver list on settings change)
- **API Layer (routes/)** imports **SBOM Module** (`sbom/images_list_converter.py`) for the images list conversion endpoint
- **API Layer (routes/sbom_fix.py)** imports **SBOM Module** (`sbom/fixer.py`, `sbom/optional_fields.py`, `sbom/parser.py`) and **Config Layer** (`sbom_settings`); accesses the **SBOM Fix Options Store** only through `request.app.state.sbom_fix_options_store` (never imports the store module directly)
- **Service Layer** imports **PURL Utils Layer** (`purl_utils/`), **Storage Layer** (`storage/interface.py`), **Resolver Layer** (`resolver/interface.py`), **URL Validator** (`url_validator.py`), **Validation Service** (`validation_service.py`), and **SBOM Module** (`sbom/`); exports `PurlResolutionService` class with constructor injection (`storage`, `resolvers`, `settings_store`, `validation_service`); exposes `settings_store` and `validation_service` as read-only properties for downstream consumers; dependencies are declared once in `__init__` instead of passed to every method; methods accept optional `resolver` parameter to tag stored records with their origin (e.g. `"import-sbom"`, `"import-csv"`); `resolve_batch()` uses `batch_semaphore_limit` from `AppSettings` for concurrency control
- **Source Archive Service** (`source_archive/`) is a separate service module: `service.py` (`SourceArchiveService`) imports **PURL Utils Layer** (`purl_utils.validate`, `normalize_with_version`), **Settings Store** (`SettingsStore`), **Source Archive Storage** (`storage/source_archive.py`), and its own `git_tags.py`, `github.py`, and `matching.py`; the process helpers from **URL Validator** (`url_validator.py`) are imported by `git_tags.py`, not `service.py`; it does not import `PurlResolutionService` and does not use the resolver chain
- **API Layer (routes/resolve.py)** accesses **Source Archive Service** through `request.app.state.source_archive_service`; it passes archive results to response models and derives `source_archive_commit_sha` from the commit archive URL
- **SBOM Enrichment Pipeline** (`sbom_enrichment.py`) imports **Service Layer** (`PurlResolutionService`), **SBOM Module** (`sbom/`), and **PURL Utils Layer** (`purl_utils/`); receives only `PurlResolutionService` via constructor injection, accessing `settings_store` and `validation_service` through its properties
- **SBOM Module** imports **PURL Utils Layer** for normalization and PURL case handling; does not import Storage or Resolver directly. `sbom/fixer.py` is a pure transformation module: it imports the standard library, Pydantic, `purl_utils` (`validate`, `case_rules`), and `optional_fields`, with no imports from Storage, Resolver, database, API schemas, or the parser. `sbom/optional_fields.py` imports only the standard library (`re`, `dataclasses`, `typing`) and has no dependency on `fixer.py`, Storage, Resolver, or the parser; `fixer.py` imports `optional_fields` (catalog/grammar/analysis/removal) but `optional_fields` never imports `fixer`
- **SBOM Fix Options Store** (`sbom_fix_options_store.py`) imports `SbomFixOptions` from `sbom/fixer.py` and provides JSON-file persistence only; it is instantiated in `main.py` as `app.state.sbom_fix_options_store`
- **PURL Utils Layer** is a standalone module — imports only `packageurl-python`, no internal project imports
- **Storage Layer** is a standalone module — imports only asyncpg, no internal project imports outside `storage/`; exports `UpsertRow` dataclass for typed batch insert, `SourceArchiveRow`, and the `SourceArchiveStorage` ABC with `PostgresSourceArchiveStorage`/`InMemorySourceArchiveStorage` implementations
- **Resolver Layer** (`resolver/`) defines the `Resolver` ABC (with `name` property and `resolve` method), `Resolution` dataclass, resolver-specific exceptions (`InvalidPurlError`, `UpstreamError`), and a `factory.py` module with `build_resolvers(settings, app_settings, searxng_url="http://searxng:8080") → list[Resolver]` that centralizes resolver initialization. `Purl2RepoResolver` wraps the purl2repo library. `DepsdevResolver` wraps the deps.dev v3 API (maven, npm, golang, pypi, nuget, cargo, gem; no API key). `ApkResolver` is a local-only fallback for Alpine Linux APK packages. `LlmResolver` wraps an OpenAI-compatible chat API, runs an unconditional tool-calling loop (`web_search` against SearXNG, `web_fetch` with an SSRF guard), receives `searxng_url` and `llm_resolver_max_tool_rounds` from the factory, and is always added last.
- **Resolver Layer** imports purl2repo, httpx, openai, and `purl_utils`; internal project code does NOT import purl2repo directly
- **PURL Utils Layer** does NOT depend on any resolver — it is resolver-agnostic
- **Config Layer** is a standalone module with no internal project imports; besides `Settings`/`StorageSettings`/`SbomSettings`, it defines `SearxngSettings` (`SEARXNG_` prefix, `url` default `http://searxng:8080`) exposed as the `searxng_settings` singleton; `main.py` and `routes/settings.py` pass `searxng_settings.url` to `build_resolvers()`
- **Web UI Layer** (`frontend/`) is a standalone Vue 3 SPA; communicates with the API Layer via HTTP (`fetch` → API endpoints); FastAPI serves the built SPA via `SPAStaticFiles` (custom `StaticFiles` subclass with `index.html` fallback for client-side routing); SPA is mounted after all API routes
- **API Layer (routes/jobs.py)** imports **Job Manager** (`job_manager.py`) for async SBOM enrichment; job endpoints are available only when PostgreSQL is available
- **Service Layer** depends on **DbAdminService** (`db_admin_service.py`) for database admin operations that wrap CSV I/O and Storage
- **Job Manager** (`job_manager.py`) imports **Job Repository** (`job_repository.py`), **SBOM Enrichment Pipeline** (`sbom_enrichment.py`), and **Service Layer** (`PurlResolutionService`)
- Tests (`tests/`) import `main:app` and FastAPI TestClient; unit tests for storage/service/purl_utils/resolvers/url_validator/sbom import them directly

## Design Rationale

- **Storage.** PostgreSQL with `asyncpg` and a thin `storage/` abstraction is the durable store: the data must survive container restarts, so Redis without persistence was rejected. No ORM is used because the schema is small and the query patterns are few, so SQLAlchemy's mapping overhead is not justified. The in-memory implementation is a deliberate graceful-degradation path, not a production backend. `schema.sql` with `CREATE TABLE IF NOT EXISTS` replaces migration tooling at the current scale.
- **Async-first boundaries.** Synchronous HTTP calls and `time.sleep()` inside async endpoints blocked the FastAPI event loop, so `Resolver.resolve()` is asynchronous, resolvers use `httpx.AsyncClient` and `asyncio.sleep()`, and the synchronous `purl2repo` library runs in `asyncio.to_thread()`.
- **Versioning.** `pyproject.toml` is the single source of truth and `frontend/package.json` is only synchronized. A separate `VERSION` file was rejected as an extra entity; git tags and `setuptools_scm` were rejected because `.git` is absent from the Docker build context and the version must advance with each task rather than each release. The runtime endpoint keeps a bump from requiring a frontend rebuild.

## Layer Responsibilities

### API Layer (`routes/`)
- Define HTTP endpoints (routes, methods, status codes) — split across `routes/resolve.py`, `routes/db_admin.py`, `routes/settings.py`, `routes/images_list.py`, `routes/ignore_patterns.py`, `routes/jobs.py`, `routes/sbom_fix.py`, `routes/logs.py`
- Validate request input via Pydantic schemas
- Delegate single PURL resolution to Service Layer (`service.resolve_purl()`)
- Enrich batch rows with source archive links via `request.app.state.source_archive_service.enrich_many()` when `find_source_archive=true`; map results by row index and never fail the request on archive lookup errors
- Delegate SBOM enrichment to `SbomEnrichmentPipeline` (`sbom_enrichment.py`) via async jobs (routes/jobs.py) — handles parsing, collection, deduplication, batch resolution, and enrichment
- Delegate CSV parsing/rendering to csv_io module (`csv_io.parse_csv_import()`, `csv_io.render_csv_export()`)
- Delegate DB admin operations to `DbAdminService` (`db_admin_service.list_purls()`, `db_admin_service.update_purl()`, `db_admin_service.list_resolvers()`, etc.) which wraps Storage Layer and CSV I/O
- Delegate async SBOM enrichment to Job Manager via `routes/jobs.py` — creates background jobs (`POST /api/v1/jobs/sbom-enrich`), queries status (`GET /api/v1/jobs/{job_id}`), downloads results (`GET /api/v1/jobs/{job_id}/result`), cancels (`POST /api/v1/jobs/{job_id}/cancel`), deletes (`DELETE /api/v1/jobs/{job_id}`), lists (`GET /api/v1/jobs`)
- Delegate SBOM-to-images-list conversion to `ImagesListConverter` (`sbom/images_list_converter.py`) — validates SBOM format, promotes container components, deduplicates by `purl`, returns conversion result with completeness flags and duplicate counts
- Delegate SBOM fixing to `fix_sbom()` (`sbom/fixer.py`) in `routes/sbom_fix.py` — validates JSON and SBOM format, parses/validates options and `remove_fields`, returns `changed`/`fixed_sbom`/`stats`/`issues`; loads and saves default options via `request.app.state.sbom_fix_options_store`
- Serve the optional-fields catalog and analysis: `GET /api/v1/sbom/fix/field-catalog` returns `FSTEC_FIELDS` + `DEFAULT_KEEP_FIELDS`; `POST /api/v1/sbom/fix/analyze` reuses the shared `_load_sbom` validation and returns `analyze_fields(data)`; both live in `routes/sbom_fix.py`
- Manage application settings via Settings Store (`GET/PATCH /api/v1/settings`); rebuilds resolver list on settings change via `_rebuild_resolvers()` using `resolver.factory.build_resolvers()`; clear validation cache via `POST /api/v1/settings/clear-validation-cache`
- Serve the web log viewer from `routes/logs.py`: `GET /api/v1/logs/history` returns a filtered buffer snapshot; `GET /api/v1/logs/stream` encodes the buffer as SSE (`hello`, `log`, `reset`, `dropped`, keep-alive); both read `request.app.state.log_buffer` and return `503 logs_unavailable` when it is missing
- Serve version/build info via `GET /api/v1/version` in `routes/version.py` from the **Version Module** (`version.py`): the application version plus optional `SBOM_GIT_SHA` / `SBOM_BUILD_DATE` build metadata; public like `/health`, which is unchanged
- Handle error responses from Service Layer and Pipeline
- Serve the Vue 3 SPA via `SPAStaticFiles` mounted at `/` in `main.py` (after all API routes); `SPAStaticFiles` falls back to `index.html` for any unmatched path, enabling Vue Router client-side routing

### Service Layer (`service.py`)
- `PurlResolutionService` class with constructor injection (`storage: Storage`, `resolvers: list[Resolver]`, `settings_store: SettingsStore | None = None`, `validation_service: UrlValidationService | None = None`)
- Orchestrate single resolution flow (`resolve_purl`): validate PURL → normalize cache key → storage lookup → URL validation (if enabled) → resolver chain (iterates resolvers, first success wins) → storage store; uses `resolver.name` property to tag stored records with the actual resolver identifier (e.g. `"purl2repo"`, `"depsdev"`)
- URL validation: when `validate_db_urls` is enabled, verify cached URLs via HEAD + multi-VCS probe (`_check_vcs`: git → svn → hg → fossil); delete invalid URLs and fall through to resolver chain; skip validation if within the cooldown window (`revalidation_cooldown_hours`, enforced per URL by the URL validation cache). Cache entries are updated with the resolved final URL when `_validate_cached_url()` receives a `UrlValidationOutput` whose `final_url` differs from the stored URL on `VALID` result. Fresh resolver results use `final_url` for any non-INVALID validation result. URL validation delegates to `UrlValidationService` when provided, otherwise calls `validate_url()` directly.
- Batch resolution (`resolve_batch`): resolve multiple PURLs concurrently via `asyncio.gather()` with semaphore limit from `AppSettings.batch_semaphore_limit` (default: 10); returns `dict[str, str]` of normalized PURL → repository URL for successful resolutions; uses `self._settings_store` for URL validation (no longer accepts it per-call)
- Store pre-existing references (`store_preexisting_references`): for SBOM components with `needs_enrichment=False`, extract VCS repository URL from `externalReferences` and store in database via `self._storage.store()`
- Map resolver `Resolution` to canonical `ResolveResponse` format (purl, repository_url, warnings, resolver, found_by, resolved_at); tag stored records with `resolver.name` (e.g. `"purl2repo"`, `"depsdev"`)
- Handle graceful degradation: if storage is unavailable, fall through to resolver
- Log errors from storage without breaking the response

### Source Archive Service (`source_archive/`)
- `SourceArchiveService` class with constructor injection (`storage: SourceArchiveStorage`, `settings_store: SettingsStore`, `tag_fetcher`, `url_checker` with production defaults `fetch_tags`/`check_archive_url`)
- `lookup(purl, repository_url, force_refresh=False) → SourceArchiveResult` — validates the PURL, builds the versioned cache key, reads/validates the archive cache, then runs GitHub parsing → `git ls-remote --tags` → deterministic exact/near matching → HEAD verification, persisting cacheable outcomes best-effort
- `enrich_many(purls, repository_urls, force_refresh=False) → list[SourceArchiveResult]` — deduplicates identical `(cache key, repository_url)` pairs, preserves input order, and bounds concurrency with a semaphore from `source_archive_concurrency`
- `matching.py` — `parse_version()`, `find_exact()`, `find_near()`: numeric-chain extraction, suffix normalization, exact-match priority, same-`major.minor` near selection; no LLM
- `git_tags.py` — `fetch_tags()` runs `git ls-remote --tags` with prompt suppression, timeout, process tracking, 5 MB output and 50 000 tag limits; `parse_ls_remote()` handles lightweight and annotated (`^{}`) refs
- `github.py` — `parse_github_repository()`, `tag_archive_url()`, `commit_archive_url()`, `check_archive_url()`: GitHub-only URL construction from validated owner/repo and 40-hex SHA, with redirected HEAD verification
- Storage failures are logged and never break the returned result; archive failures surface as per-row match/reason values, not exceptions

### Source Archive Storage (`storage/source_archive.py`)
- `SourceArchiveRow` frozen dataclass mirrors one `purl_source_archives` row (purl, version, match_type, reason, archive URLs, matched ref/version, repository URL, resolver, resolved_at)
- `SourceArchiveStorage` ABC exposes `lookup_archive(purl)` and `store_archive(row)` and is separate from the `Storage` protocol used for `resolved_purls`
- `PostgresSourceArchiveStorage` uses asyncpg `SELECT`/`INSERT ... ON CONFLICT (purl) DO UPDATE`
- `InMemorySourceArchiveStorage` keeps a PURL-keyed dictionary and is the fallback when PostgreSQL is unavailable; `main.py` selects the implementation together with the `resolved_purls` storage

### SBOM Enrichment Pipeline (`sbom_enrichment.py`)
- Orchestrate the complete CycloneDX SBOM enrichment workflow in a single class
- `SbomEnrichmentPipeline.__init__(resolution_service: PurlResolutionService)` — receives dependencies via constructor; `settings_store` and `validation_service` are accessed through `resolution_service` properties
- `SbomEnrichmentPipeline.process(sbom_data) → SbomEnrichmentResult` — executes the pipeline: validate SBOM format → collect components → deduplicate PURLs → batch resolve → store pre-existing references → enrich SBOM → build report
- Decouples HTTP layer (router) from domain orchestration logic
- Testable without FastAPI TestClient — can be instantiated with mock storage and resolvers
- Returns `SbomEnrichmentResult` dataclass with `report` and `enriched_sbom` fields

### DB Admin Service (`db_admin_service.py`)
- `DbAdminService` class with constructor injection (`storage: Storage`)
- Encapsulates database admin operations between API routes and Storage Layer
- `list_purls(params: PurlListParams) → PurlListResponse` — paginated listing with search/filter/sort
- `update_purl(purl_key: str, update: PurlUpdateRequest)` — inline edit of a PURL row
- `delete_purls(purls: list[str]) → int` — bulk delete
- `list_resolvers() → list[str]` — returns distinct resolver values from storage; consumed by `GET /api/v1/db/resolvers`
- `import_csv(text, strategy) → ImportResponse` — delegates to `csv_io.parse_csv_import()` then bulk-stores via Storage Layer
- `export_csv(purls: list[str]) → str` — fetches from Storage Layer, delegates to `csv_io.render_csv_export()`
- Testable without FastAPI TestClient — pure service with injectable Storage dependency

### Job Manager (`job_manager.py`, `job_repository.py`)
- `JobManager` class with constructor injection (`pool: asyncpg.Pool`, `resolution_service: PurlResolutionService`, `job_ttl_hours: int`)
- Async background job processing for SBOM enrichment; available only when PostgreSQL is connected
- `create_job(raw_input, filename, params) → JobRecord` — saves SBOM file to disk, creates job record with `status: queued`, enqueues job for async processing
- Background worker processes jobs: runs `SbomEnrichmentPipeline.process()` with the uploaded SBOM data, stores enriched result to disk, updates progress
- `get_job(job_id) → JobRecord | None` — returns current job status and results
- `list_jobs(limit, offset) → list[JobRecord]` — paginated job listing
- `cancel_job(job_id) → bool` — sets `cancel_requested` flag; worker checks flag between processing steps
- `delete_job(job_id) → bool` — removes job record and associated result file
- TTL-based cleanup: expired jobs are cleaned up by a periodic background task
- `JobRepository` provides PostgreSQL persistence for `JobRecord` dataclass (id, type, status, progress, params, result paths, timestamps)
- Job status lifecycle: `queued` → `running` → `completed` | `failed` | `cancelled`

### CSV I/O Module (`csv_io.py`)
- Pure functions for CSV parsing and rendering, no HTTP or Storage dependencies
- `parse_csv_import(text) → tuple[list[UpsertRow], list[dict]]` — parses CSV into typed UpsertRow objects and error list; handles BOM, comma delimiter, required column validation (`purl`, `repository_url`), RFC 4180 quoting; when `resolver` column is absent, defaults to `"import-csv"`
- `render_csv_export(rows: list[PurlRow]) → str` — renders PurlRow objects as comma-delimited CSV string with four columns (`purl`, `repository_url`, `resolver`, `resolved_at`) and automatic RFC 4180 quoting
- Dependencies: only `csv`, `io`, `json` from stdlib

### PURL Utils Layer (`purl_utils/`)
- **`__init__.py`** — `validate(purl) → PurlComponents` (raises `PurlValidationError`), `normalize(components) → str`, `normalize_with_version(components) → str` (keeps `version`, drops qualifiers/subpath), `safe_normalize(purl) → str`
- **`case_rules.py`** — `PurlCaseMode` (`"sbom_checker"` | `"purl_spec"`), the static purl-spec lowercase sets for `namespace`/`name`/`version`, the 10-type sbom-checker supplement over `packageurl.validate.DEFINITIONS_BY_TYPE`, the cached per-type flag map, and `lowercase_purl(purl, mode) → str | None`, which rebuilds only the permitted fields and preserves `qualifiers`/`subpath` verbatim (percent-encoded `/` stays `%2F`); returns `None` for an invalid PURL or when nothing changes
- `safe_normalize` wraps `validate` + `normalize` with exception handling — returns the original purl string on any error
- Validate PURL format using the official `packageurl-python` library
- Normalize PURL to `scheme:type/namespace/name` form (namespace only if present)
- `PurlValidationError` — resolver-agnostic exception for invalid PURLs
- Has zero dependency on any resolver implementation

### SBOM Module (`sbom/`)
- **`__init__.py`** — Public exports: `SbomComponent`, `CycloneDXParser`, `SbomParseError`, `collect_components`, `enrich_sbom`, `build_report`, `ProvidedByPatternItem`
- **`parser.py`** — `CycloneDXParser.parse(data) → dict` validates `bomFormat: CycloneDX`; raises `SbomParseError` on violation
- **`collector.py`** — `collect_components(sbom) → list[SbomComponent]` recursively walks `components[]` arrays; `SbomComponent` dataclass tracks purl, path tuple, needs_enrichment flag, and existing references; components with `vcs` or `source-distribution` external references are marked as not needing enrichment
- **`enricher.py`** — `enrich_sbom(sbom, components, resolved)` inserts `{"type": "vcs", "url": "..."}` into component `externalReferences` arrays at the correct paths; preserves existing references; increments `version` field by 1
- **`remover.py`** — `remove_unresolved_components(sbom, components, resolved) → list[dict]` removes components that need enrichment, have no subcomponents, and were not resolved; returns list of removed component dicts
- **`reporter.py`** — `build_report(components, resolved, skipped)` returns `{summary, results}`; only includes components with `needs_enrichment=True`; deduplicates by normalized PURL; removed components are excluded from `not_found` counts
- **`images_list_converter.py`** — `ImagesListConverter.convert(data) → ImagesListConversionResult` validates SBOM format via `CycloneDXParser`, checks if all top-level components are `type=container`, recursively collects container components from all nesting levels, promotes them to top-level, removes non-container components, deduplicates remaining containers by `purl` field (first-wins, components without `purl` treated as unique); returns `ImagesListConversionResult` with `was_transformed` flag, `images` list (with completeness flags and per-image duplicate count), and the resulting `images_list` dict
- **`fixer.py`** — `SbomFixOptions` with the base fields at the top level (`reorder`, `set_spec_version`, `spec_version`, `increment_version`, `add_timestamp`, `add_manufacturer`, `manufacturer`) and `components`, `licenses`, and `optional_fields` nested, `fix_sbom(data, options, now=None, remove_fields=()) → SbomFixResult`: deep-copies the input, removes the selected optional fields via `remove_optional_fields`, applies the enabled subset of the 16 static rules (including the three leaf-removal rules, `components.lowercase_purl` with its `purl_case_mode`, the `components.add_provided_by` matcher, the `licenses.*` rules, and their exact `Proprietary` predicate), runs the `reorder` rule last (it reorders the root, `metadata`, `metadata.component` and every component, counting each object whose key order changed), builds `FixStat` entries for every enabled rule plus the removal rows, sets `changed = any(count > 0)`, and collects `FixIssue` entries from the final document; exposes `FixStat`, `FixIssue`, `SbomFixResult`, `RULE_IDS`, and the ordering/GOST constants
- **`optional_fields.py`** — `FstecField`/`FieldInfo` frozen dataclasses; `FSTEC_FIELDS` (29-entry FSTEC catalogue) and `FSTEC_PATHS`; `DEFAULT_KEEP_FIELDS` (10 default keep paths); `FIELD_PATH_PATTERN` (path grammar) and `CONTEXT_ORDER`; `normalize_keep`/`invalid_keep_entries`/`canonical_sort_key`; `analyze_fields(data)` (direct-key inventory with status and counts, canonical order) and `remove_optional_fields(data, paths, keep)` (filters, applies, and counts removals). stdlib-only: imports `re`, `dataclasses`, `typing`; no import of `fixer`, Storage, Resolver, or the parser
- Imports `purl_utils` for PURL normalization; does not import storage or resolver modules directly. `fixer.py` has no imports from Storage, Resolver, or API schemas; `optional_fields.py` imports only the standard library

### Config Layer (`config.py`)
- Provide typed access to all runtime configuration
- Load from environment variables (set via docker-compose.yml in production, or `.env` in development)
- `Settings` class uses the `PURL2REPO_` prefix for resolver settings
- `StorageSettings` class uses the `DB_` prefix for database connection settings (`DB_URL`, etc.)
- `SbomSettings` class uses the `SBOM_` prefix for SBOM processing (`SBOM_MAX_FILE_SIZE`, default 200 MB)
- `SearxngSettings` class uses the `SEARXNG_` prefix for the internal search service (`SEARXNG_URL`, default `http://searxng:8080`); exposed as the `searxng_settings` singleton and passed into `build_resolvers()`

### Version Module (`version.py`)
- Standalone stdlib-only module (`importlib.metadata`, `os`, `pathlib`, `tomllib`, `functools`); no dependency on Storage, Resolver, or Config
- `get_app_version() → str` — resolves the `pyproject.toml` path from the src-layout parent (`Path(__file__).resolve().parents[2] / "pyproject.toml"`), else the process CWD (`/app` in the image), and reads `[project] version` from it first; falls back to `importlib.metadata.version("sbom-helper")` when the file is absent, unreadable, unparsable, or missing `[project] version`; cached once per process with `lru_cache`
- `get_git_sha() → str | None` / `get_build_date() → str | None` — read `SBOM_GIT_SHA` / `SBOM_BUILD_DATE`; a missing or blank value yields `None`
- `get_build_info() → dict[str, str | None]` — assembles `version`, `git_sha`, and `build_date` for `GET /api/v1/version`

### Settings Store (`settings_store.py`)
- JSON-based persistence for application settings (validate_db_urls, validate_sbom_refs, sbom_multiple_vcs_behavior, url_validation_timeout, resolver toggles and API keys: ecosyste.ms/depsdev/apk/llm, llm_resolver_max_tool_rounds, retry_max_attempts, retry_base_cooldown_seconds, log_level, ecosystems_max_requests_per_second, batch_semaphore_limit, batch_max_items, source_archive_timeout, source_archive_concurrency, job_ttl_hours, connectivity_url, connectivity_timeout, language, json_indent)
- `SettingsStore` class with `load() → AppSettings` and `save(settings)` methods
- `AppSettings` Pydantic model with field validation (url_validation_timeout: 1–60, retry_max_attempts: 1–10, llm_resolver_max_tool_rounds: 1–10, retry_base_cooldown_seconds: 0.5–120, batch_semaphore_limit: 1–100, source_archive_timeout: 1–300, source_archive_concurrency: 1–50, job_ttl_hours: 1–720, connectivity_timeout: 1–30)
- File path from `SETTINGS_FILE` env var (default: `./data/settings.json`)
- Graceful handling: missing file → create with defaults; corrupt JSON → log warning, return defaults

### Ignore Patterns Store (`ignore_patterns_store.py`)
- JSON-based persistence for SBOM component ignore patterns (field/pattern pairs used to exclude components from enrichment)
- `IgnorePatternsStore` class with `load() → list[dict]` and `save(patterns)` methods
- File path default: `./data/sbom_components_ignore_patterns.json`
- Graceful handling: missing file → return empty list; corrupt JSON → log warning, return empty list
- Exposed via API endpoints `GET/POST /api/v1/sbom/ignore-patterns` in `routes/ignore_patterns.py`

### SBOM Fix Options Store (`sbom_fix_options_store.py`)
- JSON-based persistence for the Fix SBOM option set in flat form: `reorder`, `set_spec_version`, `spec_version`, `increment_version`, `add_timestamp`, `add_manufacturer`, `manufacturer`, the eight `components.*` flags (`remove_leaf_missing_purl`, `remove_leaf_invalid_purl`, `remove_leaf_missing_version`, `lowercase_purl`, `filter_external_references`, `filter_properties`, `fill_missing_gost_properties`, `add_provided_by`), `components.purl_case_mode`, `components.provided_by_patterns`, and `optional_fields.keep`. Legacy nested keys (the former `root`/`metadata`/`metadata.component` objects and per-object `reorder` flags) are unknown fields to Pydantic and are ignored; there is no migration. An options file without `components.lowercase_purl` and `components.purl_case_mode` loads with the rule enabled and the `sbom_checker` mode
- `SbomFixOptionsStore` class with `load() → SbomFixOptions` and `save(options)` methods; constructor accepts an optional path for tests
- File path default: `./data/sbom_fix_options.json`
- Graceful handling: missing file → built-in defaults; corrupt JSON, I/O error, or validation failure → log warning, return built-in defaults; partial JSON is completed by Pydantic defaults
- `save()` writes `indent=2`, `ensure_ascii=False`, with a trailing newline
- Instantiated in `main.py` as `app.state.sbom_fix_options_store`; exposed via `GET/POST /api/v1/sbom/fix/options` in `routes/sbom_fix.py`

### URL Validation Cache (`url_validation_cache.py`)
- `UrlValidationCache` class wrapping `diskcache.Cache` for persistent URL validation result caching
- `get(url, max_age_seconds) → str | None` — returns cached URL if within TTL, `None` otherwise
- `put(url)` — records current timestamp for the URL
- `expire(max_age_seconds)` — removes entries older than max age
- `clear()` — clears the entire cache
- Used by `UrlValidationService` to avoid re-validating recently validated URLs within the cooldown window
- A background task in `main.py` calls `expire()` daily with `revalidation_cooldown_hours` setting as TTL

### URL Validator (`url_validator.py`)
- Validates repository URLs via HTTP HEAD + multi-VCS probe to verify the URL exists and is reachable
- `validate_url(url, timeout) → UrlValidationOutput` — performs HEAD (with `follow_redirects=True`), captures the final URL after all 3xx redirects via `str(resp.url)`, then runs `_check_vcs()` against the final URL; returns `UrlValidationOutput(result, final_url)`
- `ensure_connectivity(url=None, timeout=None) → bool` — connectivity probe against configurable URL (default `https://github.com`); raises `ConnectionError` on failure
- `_check_vcs(url, timeout) → bool | None` — unified multi-VCS probe; runs git → svn → hg → fossil sequentially with early-exit on first success; aggregation: `True` if any probe is `True`, else `False` if any is `False`, else `None`; called with the resolved final URL by `validate_url()`
- `_git_probe(url, timeout) → bool | None` — internal helper: `git ls-remote --exit-code <url>`
- `_svn_probe(url, timeout) → bool | None` — internal helper: `svn ls <url>`; exit 0 → True, exit ≠0 → False
- `_hg_probe(url, timeout) → bool | None` — internal helper: `hg identify <url>`; exit 0 → True, exit ≠0 → False
- `_fossil_probe(url, timeout) → bool | None` — combined probe: tries the authoritative /xfer protocol probe first (`_fossil_probe_xfer`), falls back to HTML footer regex (`_fossil_probe_footer`) when the xfer probe is uncertain (None)
- `_fossil_probe_xfer(url, timeout) → bool | None` — internal helper: minimal POST to `<url>/xfer` with `Content-Type: application/x-fossil-debug`; checks response Content-Type for `application/x-fossil` / `application/x-fossil-debug`; 401/403 → None; other → False; transport error → None
- `_fossil_probe_footer(url, timeout) → bool | None` — internal helper (fallback): HTTP GET with `follow_redirects=True`; status 200 + footer regex match → True; status 200 without footer → False; non-200 → False; transport error → None
- `UrlValidationResult` enum — `VALID`, `INVALID`, `NETWORK_ERROR`, `RATE_LIMITED`
- `UrlValidationOutput` dataclass — `result: UrlValidationResult`, `final_url: str | None = None`; `final_url` is `str(resp.url)` after redirects, `None` when HEAD did not execute (scheme error, cooldown, connectivity failure, HEAD exception)

### Log Buffer (`log_buffer.py`)
- `LogBuffer(maxlen=2000)` stores `LogEntry` records under a `threading.Lock`, assigns a monotonic `seq` starting at 1, and creates a random per-process `session_id`; `history()` filters by minimum level, `logger`/`job_id` substrings, and full-text `q`
- `LogCaptureFilter` drops records from `purl_resolver.routes.logs` and `purl_resolver.log_buffer`, and `uvicorn.access` records whose request path starts with `/api/v1/logs`
- `install_capture_handler(buffer)` idempotently replaces the handler marked `_sbom_log_capture`, creates a `DEBUG`-level `LogCaptureHandler`, attaches `NoiseFilter`, `LogCaptureFilter`, and `RedactingFilter` in that order, and inserts it at root position `0` (before the stdout handler); `remove_capture_handler()` detaches it
- Capture ordering runs the handler before stdout so `LogCaptureFilter` can inspect raw access-log args; `RedactingFilter` then redacts the record before the capture handler stores it and before the stdout handler renders it. `LogCaptureHandler` stores `record.getMessage()` and `record.exc_text` only, never the raw exception object
- `subscribe(after, initial)` atomically snapshots the backlog and registers a subscriber with an `asyncio.Queue(maxsize=500)`; a full queue evicts the oldest event and increments `dropped`; `unsubscribe()` detaches the subscriber; publication crosses threads through `loop.call_soon_threadsafe()`
- `format_sse_event()` and `format_log_event_id()` produce the `event:`, `id:` (`<session_id>:<seq>`), and `data:` frames consumed by `routes/logs.py`
- The buffer is in-process only: no file history, retention, or cross-container capture

### Web UI Layer (`frontend/`)
- Vue 3 SPA built with Vite + TypeScript, source in `frontend/src/`
- **Views** (`src/views/`): `HomePage.vue`, `PurlResolver.vue`, `SbomUpdater.vue`, `SbomFixer.vue`, `DatabaseAdmin.vue`, `Settings.vue`, `ImagesListConverter.vue`, `Logs.vue`, `NotFound.vue`; `logsFilters.ts` provides the Logs page's pure level-ranking, filtering, and time/line-formatting helpers
- **Components** (`src/components/`): `AppNav.vue` (navigation bar), `FileUploadZone.vue` (drag-and-drop upload), `ModalDialog.vue` (reusable modal)
- **Composables** (`src/composables/`): `useDownload.ts` (file download helper)
- **Stores** (`src/stores/`): `useSettingsStore.ts` (Pinia store for settings), `useDbAdminStore.ts` (Pinia store for database admin state — includes pagination logic via `goToPage`, `changePageSize`, `totalPages`)
- **i18n** (`src/i18n/`): `index.ts` (vue-i18n configuration with `legacy: false`), `locales/en.json` (English), `locales/ru.json` (Russian); `@intlify/unplugin-vue-i18n` Vite plugin for compile-time message compilation
- **API client** (`src/api/`): typed fetch wrappers per domain — `client.ts` (base `request<T>()` + `ApiError`), `purl.ts`, `sbom.ts` (enrichment, ignore patterns, SBOM fix), `db.ts`, `settings.ts`, `images.ts`, `logs.ts` (history fetch + `EventSource` wrapper)
- **Types** (`src/types/api.ts`): TypeScript interfaces mirroring backend response models. The SBOM fix option/stat/issue types mirror `sbom/fixer.py` (`SbomFixOptions` and nested models mirror the Pydantic option models; `SbomFixStat`/`SbomFixIssue` mirror the dataclasses); `SbomFixResponse` and `SbomFixOptionsResponse` mirror the `routes/sbom_fix.py` response payloads; `LogLevel`, `LogEntry`, `LogHistoryResponse`, `LogStreamHello`, and `LogResetEvent` mirror `log_buffer.py` and `routes/logs.py`
- **Router** (`src/router/index.ts`): Vue Router with `createWebHistory()`, 8 page routes + catch-all `/:pathMatch(.*)*` → `NotFound.vue`
- FastAPI serves the built SPA via `SPAStaticFiles` (custom `StaticFiles` subclass) mounted at `/` in `main.py`; `SPAStaticFiles` falls back to `index.html` for unmatched paths, enabling client-side routing
- Each `.vue` component uses `<style scoped>` for CSS isolation; global CSS variables in `src/assets/main.css`
- No CSS framework — design system uses CSS custom properties
- Build output: `frontend/dist/` (copied into Docker image via multi-stage build)

### Domain Layer (`purl2repo`)
- Resolve PURL strings to repository URLs with warnings and resolver attribution
- Manage internal file-based caching (independent of the Storage Layer)
- Our code does not import or modify purl2repo directly

### Resolver Layer (`resolver/`)
- **interface.py** — `Resolver(ABC)` with `name` property (returns resolver identifier string, e.g. `"purl2repo"`, `"depsdev"`, `"llm"`) and `async resolve(purl) → Resolution`; `Resolution` dataclass with `purl`, `repository_url`, `warnings`
- **factory.py** — `build_resolvers(settings, app_settings, searxng_url="http://searxng:8080") → list[Resolver]` centralizes resolver initialization; always creates `Purl2RepoResolver` from `Settings`; then conditionally adds `DepsdevResolver` (if `depsdev_enabled`), `EcosystemsResolver` (if `ecosystems_enabled`), `ApkResolver` (if `apk_resolver_enabled`), and `LlmResolver` (if `llm_resolver_enabled` and base URL/api key/model are all set — always last; receives `searxng_url` and `app_settings.llm_resolver_max_tool_rounds`; skipped with a warning if configuration is incomplete); used by both `main.py` lifespan and `_rebuild_resolvers()` in the API Layer
- **purl2repo.py** — `Purl2RepoResolver(Resolver)` wrapping purl2repo; `name` returns `"purl2repo"`; async implementation uses `asyncio.to_thread()` to offload synchronous purl2repo calls to a thread pool; `UnsupportedEcosystemError` returns `Resolution(repository_url=None)` with warning (not `InvalidPurlError`); maps `InvalidPurlError` to `InvalidPurlError`; maps `ResolutionError`/`MetadataFetchError` to `UpstreamError`
- **depsdev.py** — `DepsdevResolver(Resolver)` using the deps.dev v3 API; `name` returns `"depsdev"`; supports maven, npm, golang, pypi, nuget, cargo, gem; no API key required; enabled by default via `depsdev_enabled`; ~1 req/s rate limiting and shared `RetryConfig`; unversioned PURLs resolve against the default (or latest published) version; the SOURCE_REPO link is normalized to an HTTPS URL (strips `scm:` prefixes, converts `git://`/`ssh://`/`git@`, drops `/tree/` segments and trailing `.git`); graceful degradation on errors
- **ecosystems.py** — `EcosystemsResolver(Resolver)` using ecosyste.ms Packages API; `name` returns `"ecosyste.ms"`; async implementation uses the shared `create_http_client()` factory with `User-Agent: sbom-helper/<version> (+https://github.com/mArTi3-github/sbom-helper)` from `build_user_agent()`, `AsyncHTTPTransport(retries=2)`, and `connect_timeout=5.0`; enabled by default via settings (`ecosystems_enabled`); API key is optional and sent as the `apikey` query parameter (anonymous limit is 5000 requests/hour); configurable client-side rate limiting via `ecosystems_max_requests_per_second` app setting; URL selection prioritizes GitHub URLs; graceful degradation on errors (timeout, HTTP errors, network failures all return `Resolution` with warnings); uses `purl_utils.validate()` for PURL parsing, now with configurable retry for HTTP 429, timeout, and 5xx
- **apk.py** — `ApkResolver(Resolver)` for Alpine Linux APK packages; `name` returns `"apk"`; purely local — checks `validate().type == "apk"` and returns constant URL `https://github.com/alpinelinux/aports`; no network calls, no API key; enabled by default via `apk_resolver_enabled` setting
- **llm.py** — `LlmResolver(Resolver)` using an OpenAI-compatible chat API (`AsyncOpenAI`); `name` returns `"llm"`; optional, settings-controlled (`llm_resolver_enabled` + `llm_resolver_base_url` + `llm_resolver_api_key` + `llm_resolver_model`); always placed last; passes the `web_search` and `web_fetch` tool definitions on every chat completion and runs a tool-calling loop bounded by `llm_resolver_max_tool_rounds` (1–10, default 3; exhaustion is terminal for the PURL); `web_search` calls the SearXNG JSON API at `searxng_url` (`GET /search?q=...&format=json`, top 5 results); `web_fetch` allows only `http(s)`, resolves every hop's host and rejects private/loopback/link-local/reserved/multicast/unspecified IPs, follows at most 3 manual redirects with per-hop re-checks, caps the body at 512 KiB, and uses a dedicated client with default TLS verification; tool failures are returned to the model as text; the model's final JSON (`purl`, `status`, `repository_url`) is schema-validated and the URL is verified with an HTTP HEAD request before acceptance; failed attempts (`attempts_count` total) are fed back into the prompt
- **retry.py** — `RetryConfig` dataclass, `RetryableErrorPolicy` (retryable error classification), `RetryHelper` (async retry loop with linear backoff)
- Exceptions: `ResolverError`, `InvalidPurlError`, `UpstreamError`

## Logging and Observability

### Logging Layer (`logging_config.py`)
- `configure_logging(level)` installs a single marked `StreamHandler` on the root logger, removes any previously installed marked handler, sets the root level, and installs `NoiseFilter`, `RedactingFilter`, and `ContextFilter` in that order with `RedactingFormatter`. `NoiseFilter` runs first so it still sees the original `uvicorn.access` args before `RedactingFilter` collapses them. It also routes `uvicorn`, `uvicorn.error`, and `uvicorn.access` through the root handler (`propagate = True`, no local handlers) and pins `httpx`, `httpcore`, and `asyncio` to `WARNING`.
- `RedactingFilter` is format-first: when `record.args` is present it renders `record.getMessage()`, redacts the resulting text, stores it in `record.msg`, and clears `record.args` (so tuple/list/dict/exception-object args cannot leak); otherwise it redacts `str(record.msg)`. It also redacts an existing `record.exc_text`, populates a redacted `exc_text` from `exc_info` when none exists, and redacts `stack_info`. `RedactingFormatter.format()` re-applies `redact_text()` to the fully formatted line as a safety net.
- `redact_text(text)` masks secret key/value pairs (including JSON forms and prefixed names such as `llm_resolver_api_key`), `Authorization` values, `Bearer` tokens, and URL userinfo (with or without a username); `redact_url(url)` strips credentials from a URL or DSN while preserving scheme, host (including IPv6 brackets), port, path, query, and fragment.
- `job_context(job_id)` / `current_job_id()` expose a `ContextVar`; `ContextFilter` derives `job_part` (`[job=<id>]`) from `record.job_id` or the context, and `logger_short` by stripping the `purl_resolver.` prefix.
- `NoiseFilter` drops `uvicorn.access` records for `GET /health`, `GET` paths under `/assets/`, `/logo_`, `/favicon*`, or `/apple-touch-icon*`, and `GET /icons.svg`, but always keeps records whose status is `>= 400` (and non-GET requests). It resolves the request target through `access_request_target(record)`, which reads `record.args` first and then parses the rendered `<METHOD> <PATH> HTTP/... <STATUS>` text in `record.msg`, so stdout suppression still works after `RedactingFilter` has cleared the args on the capture handler.

### Format and Call Sites
- The line format invariant is `%(asctime)s  %(levelname)-8s  %(logger_short)s%(job_part)s  %(message)s`; `formatTime` renders UTC with milliseconds and a `Z` suffix.
- `main.py` calls `configure_logging(logging.INFO)` at module import as the bootstrap, then `configure_logging(app_settings.log_level_as_int())` in the FastAPI lifespan with the stored `log_level`.
- `PATCH /api/v1/settings` calls `_reconfigure_logging()` in `routes/settings.py`, which reloads `AppSettings` and calls `configure_logging()` with the new level; no restart is required.

### Web Log Capture
- The FastAPI `lifespan` creates `app.state.log_buffer = LogBuffer()` and installs the capture handler with `install_capture_handler()`; the `finally` block removes it with `remove_capture_handler()`. Records emitted before installation (module import and the earliest lifespan steps) are not captured.
- The capture handler sits at root position `0`, before the stdout handler, and runs with level `DEBUG`. Filters run in the order `NoiseFilter`, `LogCaptureFilter`, `RedactingFilter`.
- `LogCaptureFilter` excludes the `purl_resolver.routes.logs` and `purl_resolver.log_buffer` loggers and `uvicorn.access` records whose request path starts with `/api/v1/logs`, so the viewer traffic does not capture itself.
- `RedactingFilter` runs before the capture handler stores a record, so the buffer and the web UI receive only redacted text. Capture uses `record.getMessage()` and `record.exc_text`; the raw `exc_info` remains on the record and never enters the buffer.
- `configure_logging()` replaces only its marked stdout handler, so the capture handler survives `log_level` changes and is not duplicated; repeated `install_capture_handler()` calls also replace the previous marked handler.
- The buffer is per process and bounded to 2000 entries. The service is expected to run as a single uvicorn process; a multi-worker deployment would show only the worker that accepted the SSE connection.
- History lives in memory for the current process only: a restart starts a new `session_id` with an empty buffer, and there is no file history or retention.
- The `db` and `searxng` containers are outside this capture path. Their logs join the UI only after the cross-container log pipeline (session C).

### Redaction Policy
- Every stdout record passes through the record-level `RedactingFilter`; the formatter redaction is the second line of defense for text assembled after filtering.
- The filter is handler-scoped, not logger-scoped: `RedactingFilter` must be attached to every in-process consumer handler. The stdout handler and the web Logs capture handler both attach it; any additional consumer handler must attach it too, otherwise that handler sees the unredacted record.
- The corrupt-`settings.json` warning in `settings_store.py` logs only the file path and never includes exception text.
- `record.exc_info` remains on the record even after `exc_text` is redacted. In-process consumers (including the web Logs capture handler) render exceptions via `record.exc_text` or the configured formatter, never from the raw exception object.

### Level Policy
- Per-item resolver successes, cache hits, and expected probe failures are logged at `DEBUG`.
- Resolver errors and retries, private-IP or redirect refusals in `url_validator.py`, connectivity failures, child-subreaper failures, and unexpected exceptions are logged at `WARNING`.

### `db` and `searxng`
- These containers use native configuration only: PostgreSQL sets `log_timezone=UTC`, `log_line_prefix=%m [%p] %q%u@%d `, and `log_min_messages=warning` in `docker-compose.yml`; SearXNG disables the limiter, sets `contact_url`, and deactivates the `ahmia` and `torch` engines in `searxng/settings.yml`, with bot detection tuned in `searxng/limiter.toml`.
- Their stdout format stays owned by each upstream image and is not unified with the sbom-helper line format. The web Logs UI captures only the app process; cross-container format unification and the inclusion of `db`/`searxng` logs remain future work (session C).

## Anti-Patterns

- Importing purl2repo exception classes in the Web UI layer (Vue SPA communicates via HTTP only)
- Bypassing the API Layer — direct calls to purl2repo from the test client
- Calling purl2repo directly from the API Layer (must go through Service Layer)
- Putting SBOM enrichment orchestration logic in `router.py` — use `SbomEnrichmentPipeline` instead
- Storing state in the API Layer (the service is stateless by design)
- Extending `resolved_purls` with versioned archive rows or columns — source archives use the separate `purl_source_archives` table and `SourceArchiveStorage`
- Using the GitHub REST API or a GitHub token to list tags — source archive lookup uses `git ls-remote --tags`
- Publishing the `searxng` port or calling an external search API directly — the LLM resolver searches through the internal SearXNG service only
- Reusing the LLM client's TLS verification settings (`llm_resolver_verify_ssl`, `llm_resolver_ca_bundle`) for `web_fetch` — arbitrary external pages are fetched with default TLS verification in a separate client
- Changing the canonical response format without updating `specs/contracts/openapi.json` and `specs/contracts/api-behavior.md`
- Running outside Docker for production deployment (development-only bare uvicorn)

## Container Deployment

### Base Image
`python:3.12-slim` — glibc compatibility for purl2repo's native dependencies. Alpine (musl) is rejected due to incompatibility risk; distroless is premature for the current stage.

### Build Strategy
Multi-stage Dockerfile with a single runtime stage:
- **frontend-build stage**: `node:20-alpine` — `npm ci` + `npm run build` to produce `frontend/dist/`
- **prod stage**: `python:3.12-slim`, non-editable install, `app` user (UID 1001), HEALTHCHECK configured; copies built frontend from `frontend-build` stage

### Build Metadata
- Because `.dockerignore` excludes `.git`, the git SHA and build date cannot be derived inside the image; they are injected from the host at build time.
- `scripts/update.sh` exports `GIT_SHA="$(git rev-parse HEAD)"` and `BUILD_DATE="$(date -u +%Y-%m-%dT%H:%M:%SZ)"` before `docker compose up -d --build`.
- `docker-compose.yml` passes them as the `app` service `build.args` (`GIT_SHA: ${GIT_SHA:-}`, `BUILD_DATE: ${BUILD_DATE:-}`).
- The Dockerfile `prod` stage declares `ARG GIT_SHA` / `ARG BUILD_DATE` and maps them to `ENV SBOM_GIT_SHA` / `ENV SBOM_BUILD_DATE`, which the **Version Module** reads at runtime. Missing values yield `null` fields and do not break the app.

### Docker Compose
- `docker-compose.yml` defines app service with `${VAR:-default}` pattern for deployment-specific overrides
- `docker-compose.yml` also defines a `searxng` service (`searxng/searxng:latest`, volume `./searxng:/etc/searxng:rw`) used by the LLM resolver's `web_search`; it publishes no port, binds `SEARXNG_BASE_URL=http://searxng:8080/`, takes `SEARXNG_SECRET` from `.env` (auto-generated by `scripts/update.sh`), and the app waits for it (`depends_on` / `service_started`) and reaches it via `SEARXNG_URL` (default `http://searxng:8080`).
  The service sets `FORCE_OWNERSHIP=false` so the entrypoint does not chown the
  `./searxng` bind mount; `scripts/update.sh` repairs ownership with a throwaway
  container if an older deployment left it owned by `searxng:searxng`.
- `searxng/settings.yml` enables the `json` search format (required for the API) and disables the rate limiter (`server.limiter: false`)
- `docker-compose.yml` is the only Compose file; there is no auto-merged override.
  `docker compose up` builds the final `prod` stage.
- Environment variables are the sole configuration mechanism (twelve-factor app). No `.env` is baked into the image.

### Security
- The runtime container runs as non-root user (UID 1001)
- HEALTHCHECK monitors service availability — container marked unhealthy on repeated failure
- The `searxng` service has no published port and is reachable only on the internal compose network
- `web_fetch` in the LLM resolver enforces an SSRF boundary: `http(s)` only, resolved-IP blocking of private/reserved ranges on every redirect hop, a 3-hop redirect limit, a 512 KiB body cap, and a 15-second timeout

### Build Context
`.dockerignore` excludes `.git`, `.venv`, `__pycache__`, `.pytest_cache`, `.env` files to keep build context minimal. `pyproject.toml`, `src/`, and `frontend/` are copied separately to optimize Docker layer caching. `frontend/node_modules/` is not copied — `npm ci` in the `frontend-build` stage installs dependencies fresh.