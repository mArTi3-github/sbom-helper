# Web UI

## Description

A Vue 3 SPA with a landing page and seven tool pages: a PURL resolver page accepting one or more PURLs per request (with an optional source archive mode), an SBOM-updater page for enriching CycloneDX SBOM files, a Fix SBOM page for applying selectable normalization fixes to CycloneDX SBOM documents, a database administration page for managing the `resolved_purls` table, a settings page for application configuration, an Images List Converter page for transforming CycloneDX SBOM files into machine-readable lists of Docker container images, and a Logs page showing the live application log stream.

## Key Files

- `frontend/src/views/HomePage.vue` — landing page: hero section and tiles linking to the seven tool pages
- `frontend/src/views/PurlResolver.vue` — PURL resolver page: textarea input (one PURL per line, batch supported), optional source archive mode checkbox, resolve button, results table with per-PURL status, warnings, resolver metadata, and conditional source archive columns
- `frontend/src/views/SbomUpdater.vue` — SBOM-updater page: file upload, options, ignore patterns editor, results summary and table
- `frontend/src/views/SbomFixer.vue` — Fix SBOM page: file upload, fix options in four sections (basic fixes, `components[]` edits with a local three-column provided_by row editor and a PURL case mode selector, component license edits with an inline pattern editor, optional-fields whitelist) with master checkboxes on the first three, the optional-fields analysis card (analysis button, candidate table, two white lists), save/reset options, status card, statistics and issues spoilers, fixed-SBOM download
- `frontend/src/views/sbomFixerRules.ts` — single catalog of the 16 static fix rules (`BASE_RULES` with 5 entries, `COMPONENTS_RULES` with 8, `LICENSES_RULES` with 3: rule id, option key, before/after JSON examples) that drives the rule rows of the Fix SBOM page
- `frontend/src/components/RuleHelp.vue` — presentational rule help: round "(i)" button and an inline panel with a description (multi-line, rendered with `white-space: pre-line`) and "Before"/"After" snippets
- `frontend/src/views/sbomFixerRules.test.ts` — Vitest unit tests for the fix rule catalog
- `frontend/src/views/SbomFixer.test.ts` — Vitest unit tests for the Fix SBOM page
- `frontend/src/views/DatabaseAdmin.vue` — database administration page: filterable/sortable table, inline editing, CSV import/export, bulk delete, collapsible backup/restore help
- `frontend/src/views/Settings.vue` — settings page: URL validation, retry config, log level, JSON Format, APK resolver, deps.dev, ecosyste.ms, Libraries.io, LLM resolver, and Network & Performance cards (including source archive timeout and concurrency)
- `frontend/src/views/ImagesListConverter.vue` — Images List Converter page: file upload, conversion status card, images table, download
- `frontend/src/views/Logs.vue` — Logs page: live SSE stream, minimum-level/logger/job-id filters, full-text search, pause/resume, autoscroll, UTC/local time, clear, copy, traceback expansion, and connection/reset/dropped banners
- `frontend/src/views/logsFilters.ts` — pure helpers for the Logs page: level ranking and minimum-level matching, client-side entry filtering, UTC/local time formatting, and copyable line formatting
- `frontend/src/views/Logs.test.ts` — Vitest tests for the Logs page
- `frontend/src/views/logsFilters.test.ts` — Vitest unit tests for the Logs filter and formatting helpers
- `frontend/src/views/NotFound.vue` — 404 catch-all page
- `frontend/src/router/index.ts` — Vue Router configuration (8 page routes + catch-all)
- `frontend/src/App.vue` — Root component: layout shell with `AppNav` + `<router-view>`
- `frontend/src/components/AppNav.vue` — Navigation bar shared across all pages; DB Admin, Logs, and Settings sit in the right-side utility group, separated from the business sections
- `frontend/src/components/AppVersion.vue` — Footer component: fetches `GET /api/v1/version` on mount and renders a compact `vX.Y.Z · <sha7> · YYYY-MM-DD` line; omits absent parts and renders nothing when the request fails
- `frontend/src/api/version.ts` — Version API client: `getVersion()` returns `{ version, git_sha, build_date }` via `apiFetch`
- `frontend/src/components/FileUploadZone.vue` — Reusable drag-and-drop file upload zone
- `frontend/src/components/ModalDialog.vue` — Reusable modal dialog
- `frontend/src/components/RecentJobs.vue` — Background job status list with auto-polling
- `frontend/src/components/db/DbDataTable.vue` — Sortable/filterable PURL data table for database admin
- `frontend/src/components/db/DbFilterPanel.vue` — Search, resolver filter (dynamically populated from `GET /api/v1/db/resolvers`), and date range controls for database admin
- `frontend/src/components/db/DbImportModal.vue` — CSV import dialog with drag-and-drop upload
- `frontend/src/components/db/DbBackupHelp.vue` — collapsible help card in the database admin page with commands for the host-side `scripts/db_backup.sh` and `scripts/db_restore.sh` scripts, including the two-file backup set (PURL mappings and source archive cache)
- `frontend/src/api/client.ts` — Typed fetch wrapper with `ApiError` class
- `frontend/src/api/purl.ts` — PURL resolution API client
- `frontend/src/api/sbom.ts` — SBOM enrichment + ignore patterns + SBOM fix API client (`fixSbom`, `getFixOptions`, `saveFixOptions`, `analyzeSbom`, `getFieldCatalog`)
- `frontend/src/api/db.ts` — Database admin API client (list, update, delete, import, export)
- `frontend/src/api/settings.ts` — Settings API client
- `frontend/src/api/logs.ts` — Logs API client: `fetchLogHistory(params)` for the history endpoint and `openLogStream({initial, after, handlers})` wrapping `EventSource` with `hello`/`log`/`reset`/`dropped` handlers and a status callback
- `frontend/src/i18n/index.ts` — vue-i18n configuration (Composition API mode, `legacy: false`)
- `frontend/src/i18n/locales/en.json` — English UI strings (grouped by domain)
- `frontend/src/i18n/locales/ru.json` — Russian UI strings (identical key structure)
- `frontend/src/tests/i18n.ts` — `mountWithI18n` helper for test mounting with vue-i18n plugin
- `frontend/src/api/jobs.ts` — Background job API client (create, poll, download, cancel, list)
- `frontend/src/api/images.ts` — Images list conversion API client
- `frontend/src/types/api.ts` — TypeScript interfaces mirroring backend response models; the SBOM fix types mirror `sbom/fixer.py` (`SbomFixOptions` and its nested option models, including `LicensesFixOptions` and `ProvidedByPatternItem`, mirror the Pydantic models; `add_patterns` reuses `IgnorePatternItem`; `SbomFixStat`/`SbomFixIssue` mirror the dataclasses) while `SbomFixResponse` mirrors the `routes/sbom_fix.py` response payload and `SbomFixOptionsResponse` mirrors the options endpoint payload; `OptionalFieldsFixOptions`, `OptionalFieldStatus`, `OptionalFieldInfo`, `FstecField`, and `FieldCatalogResponse` mirror the optional-fields catalog/analysis payloads; `LogLevel`, `LogEntry`, `LogHistoryResponse`, `LogStreamHello`, and `LogResetEvent` mirror the log buffer and logs endpoints
- `frontend/src/composables/useDownload.ts` — File download helper composable
- `frontend/src/stores/useSettingsStore.ts` — Pinia store for application settings state (shared across views)
- `frontend/src/stores/useDbAdminStore.ts` — Pinia store for database admin state (filtering, sorting, selection, pagination, page size, goToPage, changePageSize, resolver list via `resolvers` ref and `fetchResolvers()` action)
- `frontend/src/assets/main.css` — Global CSS variables and resets
- `src/purl_resolver/main.py` — Mounts SPA via `SPAStaticFiles` at `/` after all API routes

## Flows

### PURL Resolution (single or batch)

```
User                   Browser (Vue SPA)             API Layer
  |                       |                           |
  | Navigate to           |                           |
  | /purl-resolver        |                           |
  |---------------------->|                           |
  |                       | GET /purl-resolver        |
  |                       | (SPA fallback, index.html)|
  |                       |-------------------------->|
  |                       | 200 index.html            |
  |                       |<--------------------------|
  |                       | Vue Router mounts         |
  |                       | PurlResolver.vue          |
  |                       |                           |
  | Enters one or more     |                           |
  | PURLs (one per line),  |                           |
  | optionally enables the |                           |
  | source archive mode,   |                           |
  | clicks "Resolve"       |                           |
  |---------------------->|                           |
  |                       | POST /api/v1/resolve/batch |
  |                       | {"purls": [...],          |
  |                       |  "find_source_archive":   |
  |                       |    true|false}            |
  |                       |-------------------------->|
  |                       | 200 {results: [...]}      |
  |                       |<--------------------------|
  | Sees results table    |                           |
  | (one row per PURL)    |                           |
  |<----------------------|                           |
```

### SBOM Enrichment

```
User                   Browser (Vue SPA)             API Layer
  |                       |                           |
  | Navigate to /sbom-updater                        |
  |---------------------->|                           |
  |                       | Vue Router mounts         |
  |                       | SbomUpdater.vue           |
  |                       | (no full-page reload)     |
  |                       |                           |
  | Selects .json file,   |                           |
  | toggles remove option,|                           |
  | clicks process button |                           |
  |---------------------->|                           |
  |                       | POST /api/v1/resolve/sbom |
  |                       | (multipart/form-data +    |
  |                       |  optional booleans)       |
  |                       |-------------------------->|
  |                       | 200 {summary, enriched}   |
  |                       |<--------------------------|
  | Sees results table    |                           |
  | with summary cards    |                           |
  | (including removed)   |                           |
  | and download button   |                           |
  |<----------------------|                           |
```

### Fix SBOM

```
User                   Browser (Vue SPA)             API Layer
  |                       |                           |
  | Navigate to /fix-sbom |                           |
  |---------------------->|                           |
  |                       | Vue Router mounts          |
  |                       | SbomFixer.vue              |
  |                       | GET /api/v1/sbom/fix/options
  |                       |-------------------------->|
  |                       | 200 {options} or defaults  |
  |                       |<--------------------------|
  |                       | GET /api/v1/sbom/fix/field-catalog
  |                       |-------------------------->|
  |                       | 200 {fstec_fields,        |
  |                       |      default_keep}        |
  |                       |<--------------------------|
  | Reviews/toggles rules,|                           |
  | optionally saves them |                           |
  |---------------------->| POST /api/v1/sbom/fix/options
  |                       |-------------------------->|
  |                       | 200 {status: "saved"}      |
  |                       |<--------------------------|
  | Selects .json file,   |                           |
  | clicks "Analyze"      |                           |
  |---------------------->|                           |
  |                       | POST /api/v1/sbom/fix/analyze
  |                       | (multipart: file)         |
  |                       |-------------------------->|
  |                       | 200 {fields: [...]}       |
  |                       |<--------------------------|
  | Checks candidate      |                           |
  | fields to remove,     |                           |
  | clicks "Fix SBOM"     |                           |
  |---------------------->|                           |
  |                       | POST /api/v1/sbom/fix      |
  |                       | (multipart: file + options |
  |                       |  + remove_fields)         |
  |                       |-------------------------->|
  |                       | 200 {changed, fixed_sbom,  |
  |                       |      stats, issues}        |
  |                       |<--------------------------|
  | Sees status card,     |                           |
  | statistics spoiler,   |                           |
  | issues report, and    |                           |
  | downloads *_fixed.json|                           |
  |<----------------------|                           |
```

### Images List Conversion

```
User                   Browser (Vue SPA)             API Layer
  |                       |                           |
  | Navigate to /images-list-converter               |
  |---------------------->|                           |
  |                       | Vue Router mounts         |
  |                       | ImagesListConverter.vue   |
  |                       | (no full-page reload)     |
  |                       |                           |
  | Selects .json file,   |                           |
  | clicks convert button |                           |
  |---------------------->|                           |
  |                       | POST /api/v1/convert/images-list
  |                       | (multipart/form-data)     |
  |                       |-------------------------->|
  |                       | 200 {was_transformed,     |
  |                       |      images, images_list} |
  |                       |<--------------------------|
  | Sees status card,     |                           |
  | images table with     |                           |
  | completeness flags,   |                           |
  | and download button   |                           |
  |<----------------------|                           |
```

The results table shows one editable `Description` field per image and a `Description field populated` status column. Descriptions present in the source SBOM are prefilled into the field; a whitespace-only value counts as missing. A warning is shown above the download button when any displayed completeness flag is set, including an empty description. The warning updates live as fields change and never disables download; `duplicates_removed` alone does not trigger the warning. On download, trimmed descriptions are written to the matching top-level component (matched by `index`), empty descriptions are removed rather than written as `""`, and no other component fields change.

### Logs

```
User                   Browser (Vue SPA)             API Layer
  |                       |                           |
  | Navigate to /logs     |                           |
  |---------------------->|                           |
  |                       | GET /logs                 |
  |                       | (SPA fallback, index.html)|
  |                       |-------------------------->|
  |                       | 200 index.html            |
  |                       |<--------------------------|
  |                       | Vue Router mounts         |
  |                       | Logs.vue                  |
  |                       |                           |
  |                       | GET /api/v1/logs/stream   |
  |                       | ?initial=200              |
  |                       |-------------------------->|
  |                       | event: hello              |
  |                       |<--------------------------|
  |                       | event: log (backlog)      |
  |                       |<--------------------------|
  |                       | event: log (live)         |
  |                       |<--------------------------|
  | Edits filters,        |                           |
  | pauses, clears, copies|                           |
  |---------------------->| (client-side only,        |
  |                       |  stream stays open)       |
  |                       |                           |
  |                       | event: reset / dropped    |
  |                       |<--------------------------|
  | Sees reset/dropped    |                           |
  | banners and status    |                           |
  |<----------------------|                           |
```

## Invariants

### PURL Resolver Page

- The page never reloads during resolution (Vue reactivity, no full-page navigation)
- Input is a textarea: one PURL per line; empty lines are ignored; multiple lines are sent as a batch to `POST /api/v1/resolve/batch`
- Results are rendered as a table with one row per input PURL (status, repository URL, warnings, resolver, found_by)
- Submit button is disabled while a request is in flight
- All states (loading, success, unresolved, error, network failure) have distinct visual representations
- Warnings within a resolved row are shown in red; the unresolved fallback message is shown in yellow; errors in red
- `found_by` and `resolver` fields are displayed in the details section when present
- A checkbox under the textarea toggles the source archive mode (`findSourceArchive`); it is unchecked by default and sends `find_source_archive: true` in the batch request only when checked
- The checkbox label is «Искать ссылку на исходники версии» / "Find source archive for the version"; the hint is «Будет указано, точная ли ссылка, близкая или только репозиторий» / "Shows whether the link is exact, near, or repository only"
- With the mode on, the table adds two columns: «Ссылка на исходники» / "Source archive" and «Совпадение» / "Match"; with the mode off, neither column is rendered
- The archive column shows the `.tar.gz` link when `source_archive_url` is present and an em-dash otherwise
- The match column renders a badge: «Точная» / "Exact", «Близкая v{version}» / "Near v{version}" (using `source_archive_matched_version`), «Только репозиторий» / "Repository only", «Не найдено» / "Not found", «Нет версии» / "No version"; no badge is rendered for an empty match
- Archive reason codes are translated from `purlResolver.archiveReason.<code>`; the translated (or raw) reason is appended to the row warnings only when not already covered by an existing warning
- The source archive mode performs no lookup when unchecked; the page preserves its loading, error, and empty-result states in both modes
- `force_refresh` has no UI control in this page; it is an API-only option

### SBOM-updater Page

- The page never reloads during enrichment (Vue reactivity, no full-page navigation)
- Upload area supports drag-and-drop and file picker (via `FileUploadZone` component)
- Process button is disabled until a file is selected
- "Remove unresolved components without subcomponents" checkbox controls `remove_unresolved_no_subcomponents` form parameter
- "Validate pre-existing URLs from SBOM" checkbox controls `validate_existing_refs` form parameter; when checked, existing VCS externalReferences in the SBOM are validated via HEAD + git ls-remote — invalid URLs trigger re-resolution
- Ignore patterns editor: dynamic rows with field/pattern inputs, add/remove buttons, save button; patterns are persisted via `POST /api/v1/sbom/ignore-patterns` and loaded on page mount
- Loading spinner is shown during server-side processing
- Results table displays: PURL (normalized), status (Found/Not found/Removed/Ignored), repository URL (clickable), found_by, resolver; all display strings are translated via i18n keys
- Summary cards show: total PURLs, found, not found, skipped, removed, ignored; labels are translated via i18n keys
- Download enriched SBOM button triggers JSON file download (via `useDownload` composable); indent size comes from `store.jsonIndent` (settings-controlled); button label is translated via i18n
- All states (empty, loading, success, partial, error, network failure) have distinct visual representations

### Fix SBOM Page

- The page never reloads during fixing (Vue reactivity, no full-page navigation)
- On mount the page loads saved options via `GET /api/v1/sbom/fix/options`, application settings (`useSettingsStore().load()` for `jsonIndent`), and the field catalog via `GET /api/v1/sbom/fix/field-catalog` in parallel (all-settled); the page is available at `/fix-sbom` and the nav/home entry uses the `sbomFixer` i18n namespace
- If loading saved options fails (network/500), the built-in defaults are used and a non-blocking warning is shown; if loading settings fails, the page still works and downloads use `jsonIndent = 4`; if the catalog request fails, the page still works with list 1 hidden and "Reset defaults" leaves the current `optional_fields.keep` unchanged (a non-critical warning is shown)
- Defaults: every static option enabled except the three `components.remove_leaf_*` flags, `components.fill_missing_gost_properties`, and the three `licenses.*` flags; `components.lowercase_purl = true` with `components.purl_case_mode = "sbom_checker"`; `components.add_provided_by = true` with the Astra default row (`purl` / `pkg:deb/astra` / «Операционная система специального назначения "Astra Linux Special Edition"»); `specVersion = "1.7"`, `manufacturer = "Positive Technologies"`, `licenses.add_patterns = []`, `optional_fields.keep` = the 10 default list-2 paths (from the catalog's `default_keep`, not a frontend copy)
- Every static rule row has a round "(i)" help button; clicking it expands an inline panel under the row inside the group card with a description of the rule and "Before"/"After" snippets of a CycloneDX JSON fragment
- At most one help panel is open at a time; clicking the same button again closes it, and pressing Escape closes the panel while focus is inside the rule's help control (for example right after clicking the "i" button); the button sits outside the rule's `<label>`, so opening help never toggles the rule's checkbox
- Rule rows are rendered from the `sbomFixerRules.ts` catalog (16 rules: `BASE_RULES` with 5 entries, `COMPONENTS_RULES` with 8, then `LICENSES_RULES` with 3) in catalog order; the order of entries in the statistics spoiler is still defined by the backend (`RULE_IDS`), not by the catalog
- The `components[]` card renders eight rule rows in catalog order: «Удалить компоненты-листья без PURL» / "Remove leaf components without PURL", «Удалить компоненты-листья с некорректным PURL» / "Remove leaf components with invalid PURL", «Удалить компоненты-листья без version» / "Remove leaf components without version", «Привести PURL к строчному регистру» / "Lowercase PURL", then the external-references filter, the properties filter, the GOST fill, and «Добавить свойство GOST:provided_by для компонентов со следующими признаками:»; the card's master checkbox, «Выбрать всё» / «Снять всё», the "(i)" help panels, the save payload, and "Reset defaults" cover all eight flags
- The lowercase-PURL rule row renders a mode selector under it (`data-purl-case-mode`) with two radio options (`data-purl-case-mode-option="sbom_checker"` and `="purl_spec"`) bound to `options.components.purl_case_mode`; `sbom_checker` is selected by default and by "Reset defaults"; both radios are disabled while `components.lowercase_purl` is off, and the selected mode is kept in state and saved independently of the rule's enabled state; "select all"/"clear all" change only the boolean flags and never the mode
- The help panel for `components.lowercase_purl` has two labelled blocks (sbom-checker and purl-spec) separated by blank lines; `RuleHelp.vue` renders the description with `white-space: pre-line` so the line breaks survive
- Options are grouped into four sections: «Базовые правки» / "Basic fixes" (`data-group="basic"`), «Правки массива components[]» / "components[] edits" (`data-group="components"`), «Правки, касающиеся лицензий компонентов» / "Component license edits" (`data-group="licenses"`), and the optional-fields whitelist card; the license card sits between the `components[]` card and the optional-fields card; there are no separate `root`, `metadata`, or `metadata.component` cards
- Base rule labels carry the JSONPath so each item is unambiguous without an object-scoping heading: `$.specVersion`, `$.version`, `$.metadata.timestamp`, `$.metadata.component.manufacturer`. The one exception is `reorder`: it covers several objects, so its label stays short («Упорядочить поля» / "Reorder fields") and the full list of objects and key orders lives in its help panel. Labels inside the `components[]` and `licenses` cards stay short because the card heading already scopes them
- The basic-fixes card, the `components[]` card, and the license card each have a master checkbox: checked when all its child options are on, indeterminate when only some are; toggling it sets all its children (the basic master covers the five base flags and leaves text values untouched, the components master covers the eight `components.*` flags, the license master covers the three `licenses.*` flags and leaves the pattern rows untouched); "select all"/"clear all" buttons operate on their own card only
- The license card renders its three rule rows (filter non-proprietary, add proprietary, remove proprietary source references) with the same "(i)" help panels as other rules. Under `licenses.add_proprietary` an inline pattern editor shows one row per `{field, pattern}` pair with "Field", "contains", "Value", and a remove-row button, plus an "Add row" button; an empty saved list renders one empty row. All pattern inputs and the add/remove buttons are disabled while `add_proprietary` is off, and turning the rule off keeps the rows
- Pattern rows are trimmed and rows with an empty field or value are dropped before saving settings and before running a fix, so blank pairs never reach the server. The license card has no save button of its own: "Save settings" persists the flags together with the normalized `add_patterns` list through the shared options endpoint
- Under `components.add_provided_by` the `components[]` card renders a local three-column row editor (field, "contains" separator, value, certified-product name) with a remove-row button and an "Add row" button, using `data-provided-by-row`, `data-provided-by-field`, `data-provided-by-value`, `data-provided-by-name`, `data-action="add-provided-by"`, and `data-action="remove-provided-by"`. All inputs and row buttons are disabled while the rule is off, and the entered rows survive toggling. A saved empty list renders one empty row; rows are trimmed and rows with any blank field are dropped on save and on fix; "Reset defaults" restores the single Astra row
- The `specVersion` text input is enabled only while `set_spec_version` is checked; the `manufacturer` text input (next to `add_manufacturer`) is enabled only while that rule is checked, and its value is saved with the options
- The current form values are used for a run immediately; "Save settings" persists them via `POST /api/v1/sbom/fix/options` and shows "Saved" or the translated save error next to the button; "Reset defaults" restores built-in defaults (static options including the eight `components.*` flags and the three `licenses.*` flags, `spec_version`, `manufacturer`, and `optional_fields.keep`) locally without saving, collapses the pattern editor to one empty row without restoring saved patterns, and restores the Astra provided_by row
- The options toolbar is sticky at the top of the viewport while the options panel scrolls, so «Сохранить настройки» remains visible above every card
- The toolbar shows «Есть несохранённые изменения» when the current normalized options differ from the last loaded or saved snapshot, and «Сохранено» after a successful save when no further edits occurred
- «Сохранить настройки» is disabled until the saved options have loaded successfully, while a save request is in flight, and when there are no changes. A failed options load keeps the button disabled even after edits, so the server's saved settings cannot be overwritten by built-in defaults
- «Вернуть значения по умолчанию» does not update the saved snapshot; the options remain in the unsaved state only when the restored values differ from that snapshot, and the button stays disabled otherwise
- Saving while the user edits again leaves the toolbar in the unsaved state; it does not report «Сохранено» for edits made after the request payload was captured
- A new file selection resets results, errors, the analysis result, and the selected removal paths, but keeps the current options
- The optional-fields card (`data-group="optional-fields"`, after the license card and before the fix toolbar) presents a cosmetic-cleanup explanation; its "Analyze" button is disabled without a file and while a request is in flight; before analysis it shows a hint to load a file and run the analysis; after analysis it renders a candidate table (path, occurrence count, checkbox) with "Select all"/"Clear all" buttons acting only on candidates, and an empty-state message when no optional fields are found
- Candidates are computed from the analysis result: only `additional` fields whose path is not in `optional_fields.keep`. Editing the keep list immediately recomputes candidates without re-uploading the file; a path removed from the candidate set (e.g. added to the keep list) is also dropped from the selection
- List 1 (read-only FSTEC reference) is rendered inside a collapsed-by-default `<details data-role="fstec-list">` as a path/status table with localized statuses and condition notes. List 2 is an editable `<textarea data-role="keep-list">` (one path per line) with an inline validation error after a failed save
- "Fix SBOM" sends `remove_fields` only from the accepted candidates (the selected paths); the fix request passes the full option set including `optional_fields.keep`
- The "Fix SBOM" button is disabled until a file is selected and while a request is in flight; a spinner is shown during processing
- The results area shows a status card ("changes applied" / "no changes required"), a statistics spoiler open by default (all enabled static rules, including zero counts, plus removal rows), and either a green "no issues remaining" card or an issues spoiler closed by default with the issue count; the issues table is rendered only while the spoiler is open and scrolls within a bounded height
- Statistics and issue labels are translated via i18n; a stat row with `field` is rendered as the localized `optional_fields.remove` label plus the path, while other rows use the localized rule name; issue details are formatted from `details` (for example the missing GOST names joined by commas); long values wrap and are shown in full, no `title` tooltip is used, and the issues table scrolls only vertically (its wrapper has `overflow-x: hidden`); unknown issue codes fall back to the bare code
- The "Download fixed SBOM" button triggers a JSON download via `useDownload`; the file name is `<input name without .json>_fixed.json` and the indent comes from `store.jsonIndent` (settings-controlled)
- All states (empty, loading, changed, unchanged, with/without issues, error, network failure) have distinct visual representations
- API errors are translated via `t('errors.' + errorCode, errorData)`; network failures use `errors.network_error`; unexpected errors use `errors.unexpected_error`

### DB-Admin Page

- The page never reloads during data operations (Vue reactivity, no full-page navigation)
- Resolver filter dropdown is dynamically populated on mount via `fetchResolvers()` call to `GET /api/v1/db/resolvers`; on fetch failure, dropdown shows only «Any» (graceful degradation)
- All columns are displayed by default (no visibility checkboxes)
- All states (loading, empty, error, success) have distinct visual representations
- Edits update via PATCH and re-fetch the current page
- Export exports the currently selected rows via comma (`,`) delimited CSV; button shows selected count and is disabled when no rows are selected
- Import accepts comma (`,`) delimiter; UTF-8 encoding (BOM handled automatically); first row must contain headers; required columns: `purl`, `repository_url`; optional columns: `resolver` (default `import-csv`), `resolved_at`; values containing commas must be quoted per RFC 4180
- Import modal includes a collapsible CSV format reference section listing required/optional columns and a multi-column example using `,` delimiter
- Import strategy radio labels: "Overwrite existing" (upsert) and "Skip existing" (skip_existing)
- Import modal supports drag-and-drop for CSV files (via `FileUploadZone` and `ModalDialog` components)
- A collapsible "Database backup and restore" help card below the table documents the host-side scripts `scripts/db_backup.sh` and `scripts/db_restore.sh`; a backup set is two files (PURL mappings and source archive cache), restore accepts one or both files in any order, uses `merge` by default (missing PURLs only) and `--mode replace --yes` for a full table replacement. The card is informational and makes no API calls.
- Pagination is managed by `useDbAdminStore` (Pinia store with `goToPage`, `changePageSize`, `totalPages` computed state)

### Settings Page

- Settings page is accessible at `/settings` via Vue Router; nav-bar link present on all pages (via `AppNav` component)
- Language card: dropdown selects UI language (`en` or `ru`); choice is persisted to `localStorage` immediately and to backend via `PATCH /api/v1/settings` with `language` field
- URL Validation card: toggle switch controls `validate_db_urls`, number input controls `url_validation_timeout` (1–60 seconds), number input controls `revalidation_cooldown_hours` (0–720, default 24; 0 disables cooldown)
- Network & Performance card: inputs control `batch_semaphore_limit` (1–100), `batch_max_items` (1–1000), `connectivity_url` (text, saved on blur), `connectivity_timeout` (1–30), `source_archive_timeout` (1–300 seconds, step 0.5, default 30), and `source_archive_concurrency` (1–50, default 5); the source archive inputs auto-save on change through the shared debounced settings update
- Retry Configuration card: number input controls `retry_max_attempts` (1–10), number input controls `retry_base_cooldown_seconds` (0.5–120)
- Log Level card: dropdown controls `log_level` (DEBUG, INFO, WARNING, ERROR, CRITICAL)
- APK Resolver card: enable toggle (controls `apk_resolver_enabled`), no API key, Alpine Linux APK packages resolve to `https://github.com/alpinelinux/aports` as a fallback
- Deps.dev Resolver card: enable toggle (controls `depsdev_enabled`), no API key required
- ecosyste.ms Resolver card: enable toggle, optional API key input (for higher rate limits), rate limit input (`ecosystems_max_requests_per_second`, 0.1–100), status badge (set/not set), clear button
- Libraries.io Resolver card: enable toggle, API key input, status badge (set/not set), clear button, link to libraries.io login
- LLM Resolver card: enable toggle, OpenAI-compatible base URL, API key (status badge, clear button), model name, attempts count (1–10), maximum search rounds ("Max search rounds", `llm_resolver_max_tool_rounds`, 1–10), timeout (1–600 s); card controls are disabled while the resolver is off
- Settings are loaded from `GET /api/v1/settings` on page mount
- Settings are auto-saved to `PATCH /api/v1/settings` on field change (toggle/select/number) or on blur for password inputs; changes are debounced at 500ms
- Success and error feedback is shown via a single toast in the bottom-right corner of the viewport (3s for success, 5s for error); toast messages are translated via i18n keys
- JSON Format card: select controls `json_indent` (1 space, 2 spaces, 4 spaces; default 4); description explains the setting affects downloaded SBOM and Images List files
- Component is covered by `frontend/src/views/Settings.test.ts` (Vitest) with tests for auto-save, debounce, blur logic, success/error toast, clear-token behaviour, and the source archive timeout/concurrency inputs

### Images List Converter Page

- The page never reloads during conversion (Vue reactivity, no full-page navigation)
- Upload area supports drag-and-drop and file picker (via `FileUploadZone` component)
- Convert button is disabled until a file is selected
- Loading spinner is shown during server-side processing
- Status card displays: "No transformation needed" (green) if `was_transformed=false`, or "Transformation applied" (yellow) if `was_transformed=true`; `was_transformed` is true when containers were promoted from nested levels or when duplicate containers (same `purl`) were removed; status messages are translated via i18n keys
- Results table columns (translated via i18n): Image name, Version, Components populated, Name field populated, Properties populated, Duplicates removed
- Completeness flags use ✅ (green) when condition is met, ❌ (red) when not; empty cells only when condition is met and flag is positive
- Version cell shows ❌ inline when version is missing
- "Duplicates removed" column shows the number of container components with the same `purl` that were removed; shows em-dash (`—`) when no duplicates were removed
- Download image list button triggers JSON file download (via `useDownload` composable); indent size comes from `store.jsonIndent` (settings-controlled); button label is translated via i18n
- All states (empty, loading, success, error, network failure) have distinct visual representations

### Logs Page

- The page is available at `/logs`; the `nav.logs` link sits in the right-side utility group beside Settings, and the home tile precedes the Settings tile.
- On mount the page opens one `EventSource` to `/api/v1/logs/stream?initial=200` and closes it on unmount; the stream carries the initial backlog, so the page does not issue a separate history request.
- The stream is live-only for the current process: the backend buffer holds 2000 entries in memory, history ends at a process restart, and the page starts a new empty session with a new `session_id`.
- The page keeps up to 5000 records in a client-side buffer; when it overflows, the oldest lines are discarded and a banner reports the discarded count.
- Minimum level, logger, job id, and search are applied on the client to the retained buffer. Changing them never reconnects or interrupts the SSE stream.
- The minimum level defaults to `INFO`. Selecting `DEBUG` shows debug records only when `log_level=DEBUG`; otherwise the page shows the current capture level and a link to Settings, because capture does not lower the application log level.
- The logger filter is an exact select built from the logger names present in the buffer plus an "All loggers" option; the job-id filter and search are case-insensitive substrings; search covers `message` and `exc_text`.
- Pause freezes the display at the sequence number of the moment of pause while incoming records continue to accumulate; the counter shows how many new records arrived, and resume or "jump to latest" reveals them and clears the counter.
- Autoscroll is enabled by default; scrolling up disables it, and the "jump to latest" button re-enables it and scrolls to the end.
- Time is rendered in UTC by default and the UTC/local selector is persisted in `localStorage` under `logsTimezone`.
- The client deduplicates by `seq`. On `reset` it clears the timeline and shows a reset banner; on `hello` with a different `session_id` it also clears the timeline, which prevents stale `Last-Event-ID` state after a restart.
- The page shows connection status (`connecting`, `live`, `reconnecting`, `closed`), a `dropped` banner for events lost by a slow subscriber, and a separate banner for records discarded from the client buffer.
- Clear empties the view and resets the reset/dropped banners; copy writes the visible lines, including tracebacks, to the clipboard; records with `exc_text` expose an expandable traceback.
- The page uses no authentication, matching the internal API, and is intended for the trusted network.
- The Logs page shows the `app` process only; `db` and `searxng` logs are absent until the cross-container log pipeline (session C). A multi-worker deployment would show only the worker that accepted the stream.

### Page Layout

- Every page uses the shared `.page-container` (`max-width: 1400px`, `padding: 2rem 1rem`) defined in `frontend/src/assets/main.css`
- Settings uses `.page-container--narrow` (`max-width: 720px`)
- The Home page uses the wide container, but its `.tiles-grid` is capped at `1200px` and tiles at `360px`
- `App.vue` supplies a full-width `<main>` with `flex: 1` and no page padding
- The 404 page uses the narrow container
- The Images List table uses `table-layout: fixed`, percentage column widths, `min-width: 1040px`, and a horizontally scrollable wrapper, so it fits at 1280 px and scrolls only on narrower screens
- The description textarea has no fixed minimum width

### Global

- All pages share a consistent navigation bar via `AppNav` component (Vue Router `<router-link>`): logo (home), the business sections PURL Resolver, SBOM Updater, Fix SBOM, Images List Converter, and a right-side utility group with DB Admin, Logs, and Settings; DB Admin, Logs, and Settings are not part of the business sections
- The shared footer renders `AppVersion` after the GitHub link: `vX.Y.Z · <sha7> · YYYY-MM-DD`, where `<sha7>` is the first 7 characters of `git_sha` and the date is the `YYYY-MM-DD` part of `build_date`; absent parts are omitted, and the component renders nothing when the version request fails, so the footer never breaks
- The home page shows seven tiles (one per tool page) linking to `/purl-resolver`, `/sbom-updater`, `/fix-sbom`, `/images-list-converter`, `/db-admin`, `/logs`, and `/settings`; the service tiles follow the same order as the right-side navigation group
- Vue Router uses `createWebHistory()` (HTML5 history mode, no hash)
- Catch-all route (`/:pathMatch(.*)*`) renders `NotFound.vue` for unknown paths
- SPA is served by FastAPI via `SPAStaticFiles` (custom `StaticFiles` subclass with fallback to `index.html` for client-side routing)
- API routes are registered before the SPA mount — API paths always take priority
- Each `.vue` component uses `<style scoped>` for CSS isolation
- Global CSS variables and resets are in `frontend/src/assets/main.css`
- Most TypeScript interfaces in `frontend/src/types/api.ts` mirror `src/purl_resolver/schemas.py` — any schema change must be reflected in both; the SBOM-fixer option types mirror `src/purl_resolver/sbom/fixer.py`, and `SbomFixResponse` mirrors the `src/purl_resolver/routes/sbom_fix.py` response payload
- All user-facing strings are translated via `vue-i18n` (Composition API mode, `legacy: false`); locale files at `frontend/src/i18n/locales/{en,ru}.json` share identical key structure
- Initial locale detection: `localStorage.getItem('locale')` → `navigator.language` (if starts with `ru`) → `'en'` (fallback); locale is persisted to `localStorage` on change and synced to backend via `PATCH /api/v1/settings` `language` field
- All error responses from the API return machine-readable `error` codes (no `message` field); the frontend translates error codes via `t('errors.' + errorCode, errorData)`

### Test Coverage

Frontend unit tests are written with **Vitest 4.1.9**, `@vue/test-utils 2.4.11`, and `happy-dom`. All tests follow the conventions established in `frontend/src/views/Settings.test.ts`:

- Explicit imports from `'vitest'` (no globals).
- Module-level API mocking via `vi.mock('../api/<module>')`.
- Fake timers via `vi.useFakeTimers()` + `vi.advanceTimersByTime()` + `await flushPromises()`.
- Vue mounting via `mountWithI18n()` (from `src/tests/i18n.ts`) + `await flushPromises()` for initial loads; `mountWithI18n` wraps `@vue/test-utils` `mount()` with vue-i18n plugin pre-installed.

**Tested files:**

- `frontend/src/views/Settings.test.ts` — auto-save, debounce, blur logic, success/error toast, clear-token behaviour, and source archive timeout/concurrency inputs.
- `frontend/src/views/PurlResolver.test.ts` — resolve flow, details toggle, ApiError and network errors; source archive mode checkbox, `find_source_archive` request flag, conditional archive columns, and `exact`/`near`/`repository_only`/`not_found`/`no_version` badges.
- `frontend/src/views/SbomUpdater.test.ts` — ignore-patterns editor (add/remove/save), process flow, AbortSignal passed to `resolveSbom`.
- `frontend/src/views/SbomFixer.test.ts` — option loading and fallback warning, master/indeterminate checkboxes, select/clear all, license card (master and pattern editor add/remove/disable/gating), provided_by editor (Astra default row, load/add/remove, disabled while off, values kept on toggle, normalization and incomplete-row dropping, sent on save and fix, reset restores the Astra row), PURL case selector (default enabled with `sbom_checker`, radios disabled while the rule is off, selected mode saved and sent on fix, reset restores `sbom_checker`, help panel describes both modes), pattern normalization on save and fix, reset defaults, save/reset status, spec-version and manufacturer input gating, analysis flow (analyze, unchecked candidates, keep-list filtering), candidate select/clear all, `remove_fields` on fix, read-only FSTEC list, new-file reset, catalog-failure degradation, fix flow, statistics (including `field` rows) and issues spoilers, issue-label fallback, downloads (`jsonIndent` fallback to 4), `ApiError` and network errors.
- `frontend/src/views/sbomFixerRules.test.ts` — 16-rule catalog (`BASE_RULES` 5 + `COMPONENTS_RULES` 8 + `LICENSES_RULES` 3, unique ids), base group starts with the merged `reorder` rule, removed rule ids absent, `components.lowercase_purl` present and positioned after the three leaf-removal rules, `components.add_provided_by` present and positioned after `fill_missing_gost_properties`, valid before/after JSON examples, labels and help texts present in both locales.
- `frontend/src/views/ImagesListConverter.test.ts` — conversion flow, status cards (transformed / not transformed), JSON download.
- `frontend/src/views/Logs.test.ts` — stream opening with `initial=200`, entry and traceback rendering, minimum-level/logger/job-id/search filtering, pause/resume without dropping entries, clear/copy, reset/new-session timeline clearing, connection and dropped banners, and the capture-level hint from settings.
- `frontend/src/views/logsFilters.test.ts` — minimum-level ranking (INFO includes higher severities and excludes DEBUG), logger/job-id/search matching, UTC formatting, and copyable line formatting.
- `frontend/src/api/logs.test.ts` — history query construction, stream event dispatch (`hello`, `log`, `reset`, `dropped`), status callbacks, and `close()`.
- `frontend/src/views/DatabaseAdmin.test.ts` — filter, sort, select, inline edit (Enter/Escape/blur), single and bulk delete (confirm branches), CSV export, CSV import (upsert / skip_existing), backup/restore help card rendering, pagination (next page, page size), ApiError and network errors.
- `frontend/src/composables/useDownload.test.ts` — `downloadJson` blob/anchor behaviour, `safeUrl` dangerous-protocol rejection (javascript, data, vbscript).
- `frontend/src/components/RecentJobs.test.ts` — job status icons, polling, cancel/delete flow.
- `frontend/src/components/AppNav.test.ts` — DB Admin link lives in the right-side utility group, and right-side links are ordered DB Admin, Logs, Settings.

**Deliberately not tested (YAGNI):** `NotFound.vue`, `FileUploadZone.vue`, `ModalDialog.vue`, `DbDataTable.vue`, `DbFilterPanel.vue`, `DbImportModal.vue` — trivial or purely presentational components with minimal logic; tests would yield low signal-to-noise.

Run all frontend tests:

```bash
npm test --prefix frontend
```

Run with coverage:

```bash
npm run test:coverage --prefix frontend
```
