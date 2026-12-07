# SBOM Fixing

## Purpose

Synchronous normalization of a CycloneDX SBOM JSON document. The service applies a selected subset of 16 named static rules plus analysis-driven removal of optional fields, and returns the fixed document with per-rule statistics and a report of defects that remain after the fixes.

The domain targets a fixed catalogue of formal defects. It is not a full FSTEC compliance pass; producing a fully compliant SBOM is another service's responsibility. Optional-field removal is a cosmetic cleanup of additional CycloneDX fields, not a compliance pass.

The operation is synchronous and stateless apart from the options file. No PostgreSQL and no background queue are required.

## Rules

Each rule mutates a deep copy of the input. Disabled rules leave their fields untouched.

| # | Rule ID | Default | Effect |
|---|---|---|---|
| 1 | `reorder` | on | Apply canonical key order to root, `metadata`, `metadata.component` and every component in the root `components[]` tree |
| 2 | `set_spec_version` | on | Set `specVersion` and update the `bom-X.Y.schema.json` segment of `$schema` when present |
| 3 | `increment_version` | on | Increment an integer `version` by 1 |
| 4 | `add_timestamp` | on | Add `metadata.timestamp` only when absent, `null` or empty |
| 5 | `add_manufacturer` | on | Write `metadata.component.manufacturer.name` when the existing value is missing or invalid |
| 6 | `components.remove_leaf_missing_purl` | off | Remove leaf components without a usable `purl` |
| 7 | `components.remove_leaf_invalid_purl` | off | Remove leaf components whose `purl` fails validation |
| 8 | `components.remove_leaf_missing_version` | off | Remove leaf components without a usable `version` |
| 9 | `components.lowercase_purl` | on | Lowercase permitted PURL fields according to `purl_case_mode` |
| 10 | `components.filter_external_references` | on | Keep only `vcs` and `source-distribution` external references |
| 11 | `components.filter_properties` | on | Keep only properties whose name starts with `GOST:` |
| 12 | `components.fill_missing_gost_properties` | off | Add missing `GOST:attack_surface=no` and `GOST:security_function=no` properties |
| 13 | `components.add_provided_by` | on | Add `GOST:provided_by` from the first matching `provided_by_patterns` row |
| 14 | `licenses.filter_non_proprietary` | off | Keep only `Proprietary` license entries |
| 15 | `licenses.add_proprietary` | off | Add a `Proprietary` entry to matching components |
| 16 | `licenses.remove_proprietary_source_references` | off | Remove `vcs` / `source-distribution` references from proprietary components |

The frontend rule catalogue (`frontend/src/views/sbomFixerRules.ts`) mirrors this table for the Fix SBOM page. The exact per-rule semantics live in `src/purl_resolver/sbom/fixer.py` and its tests.

## Optional-field removal

Removal is driven by `remove_fields`, a per-request list of paths. It is not persisted in options.

- The FSTEC catalogue is read-only. Its paths are never offered for removal and are dropped from `remove_fields` if requested.
- `optional_fields.keep` is a user-editable "do not remove" list. Its paths are never removed.
- A path is one of `root.<field>`, `metadata.<field>`, `metadata.component.<field>` or `components[].<field>`, where `<field>` matches `[A-Za-z0-9_$@.-]+`.
- `components[].<field>` applies only inside the root `components[]` tree, at every nesting level. `metadata.component` and its nested components are outside this tree.
- The whole key is removed, regardless of its value shape.
- `metadata.component.components` is a direct key of `metadata.component` and can be removed whole; its subtree is never scanned.
- `analyze_fields` counts direct keys of the root, `metadata`, `metadata.component` and all components. It does not descend into field values.
- Fix and options loading are tolerant: invalid, FSTEC and keep-list entries are ignored. Saving options is strict: `POST /api/v1/sbom/fix/options` rejects invalid keep entries with `400 invalid_options`.

## Scope and order

- All `components.*` and `licenses.*` rules apply only to the root `components[]` tree, including nested components. They never touch `metadata.component`.
- The leaf set is computed once before the removal phase. A component with a non-empty `components` array is never removed by leaf-removal rules, even when its children were removed in the same run.
- `components.lowercase_purl` runs after the leaf-removal rules and before the other `components.*` rules.
- `components.fill_missing_gost_properties` runs before `components.add_provided_by`, so a `properties` array created by the fill rule is available.
- `components.add_provided_by` runs before the `licenses.*` rules and before issue collection. A component that received the property in the same run is exempt from `component.missing_source_reference`.
- The `licenses.*` rules run after `components.*` and before `reorder`.
- `reorder` runs last, after every mutation.
- Optional-field removal runs before `add_manufacturer`.

## Invariants

- The input document is never mutated; fixing works on `copy.deepcopy(data)`.
- Every enabled static rule appears in `stats` in canonical order, including zero counts. Disabled rules do not appear.
- Removal rows use `rule_id = "optional_fields.remove"` and include `field`; they follow the static rows.
- `changed` is true if and only if at least one `stat.count > 0`.
- Issues describe the final fixed document only. Rules never emit issues, so there are no cascading duplicates.
- Protected paths are never removed: FSTEC paths and `optional_fields.keep` entries are dropped from `remove_fields` without error.
- `spec_version` is validated as `^\d+\.\d+$` regardless of `set_spec_version`.
- `manufacturer` is trimmed and must be non-empty regardless of `add_manufacturer`.
- An existing non-empty `metadata.timestamp` is never overwritten.
- Nothing is removed by default: leaf removal requires enabling its rules, and optional-field removal requires an explicit `remove_fields` selection.
- A component with a non-empty `components` array is always kept by leaf-removal rules; non-object array items are always kept.
- `components.lowercase_purl` rewrites only permitted `namespace` / `name` / `version` fields. `qualifiers`, `subpath` and unchanged fields are preserved verbatim; a percent-encoded `/` stays `%2F`.
- The `cpan` namespace is never lowered in either PURL case mode.
- The PURL type is lowercased only as part of a rewrite triggered by a permitted field.
- `components.add_provided_by` writes at most one `GOST:provided_by` entry per component and never duplicates an existing entry.
- A filled `GOST:provided_by` value is never overwritten; an empty or non-string value is filled in place in the first matching entry.
- The proprietary predicate is exact: only an object entry with `license.name == "Proprietary"` counts. `license.id` and `expression` never count.
- `licenses.filter_non_proprietary` deletes the `licenses` key when it empties the array.
- `licenses.add_proprietary` never duplicates an existing proprietary entry.
- `licenses.remove_proprietary_source_references` keeps `externalReferences` as an array, possibly `[]`, and never deletes the key.
- Unexpected field types never raise and never produce HTTP 500; the affected rule skips the node and the collector reports an `invalid_*` issue.
- Statistics and issues are complete; the UI may collapse them, but the API returns the full lists.

## Configuration

- `SbomFixOptionsStore` persists options to `./data/sbom_fix_options.json` by default. The constructor accepts a path override for tests.
- A missing file yields built-in defaults. Corrupt JSON, an I/O error or a validation failure logs a warning and yields built-in defaults. A partial JSON object is completed by Pydantic defaults.
- `save()` creates the parent directory and writes JSON with `indent=2`, `ensure_ascii=False` and a trailing newline.
- Upload limit: `SBOM_MAX_FILE_SIZE` (default 200 MB).

## Related code

- `src/purl_resolver/sbom/fixer.py` — rule implementations, option models, `fix_sbom()`, stats and issue collection.
- `src/purl_resolver/sbom/optional_fields.py` — FSTEC catalogue, keep list, path grammar, analysis and removal.
- `src/purl_resolver/purl_utils/case_rules.py` — PURL case tables and `lowercase_purl()`.
- `src/purl_resolver/routes/sbom_fix.py` — HTTP endpoints.
- `frontend/src/views/SbomFixer.vue` and `frontend/src/views/sbomFixerRules.ts` — Fix SBOM page and rule catalogue.

## Related specs

- [`architecture/layers.md`](../architecture/layers.md) — SBOM module boundaries.
- [`domains/web-ui.md`](./web-ui.md) — Fix SBOM page.
- [`contracts/api-behavior.md`](../contracts/api-behavior.md) — endpoint errors and response semantics.
