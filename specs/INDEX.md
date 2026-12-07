# Specs INDEX

## Task → Spec Mapping

| Task | Spec to Read |
|---|---|---|
| Add a new API endpoint | `contracts/api-contract.md`, `architecture/layers.md` |
| Change the resolution logic | `domains/purl-resolution.md` |
| Modify the web UI | `domains/web-ui.md` |
| Change page width, shared page container, or wide table layout | `domains/web-ui.md` |
| Change error handling strategy | `domains/purl-resolution.md`, `contracts/api-contract.md` |
| Add configuration parameter | `domains/purl-resolution.md` |
| Remove GitHub token functionality (deleted feature) | `domains/purl-resolution.md`, `contracts/api-contract.md`, `domains/web-ui.md` (already updated) |
| Change how purl2repo is called | `architecture/layers.md`, `domains/purl-resolution.md` |
| Add a new layer or module | `architecture/layers.md`, `META.md` |
| Make a breaking API change | `contracts/api-contract.md` (Breaking Change Checklist) |
| Understand the full system | `architecture/layers.md` first, then domain specs |
| Add a fallback resolver | `architecture/layers.md`, `decisions/`, `domains/purl-resolution.md` |
| Change Dockerfile or docker-compose | `architecture/layers.md` |
| Add a new container to docker-compose | `architecture/layers.md` |
| Add or change database integration | `architecture/layers.md`, `domains/purl-resolution.md` |
| Add or modify storage layer | `architecture/layers.md` |
| Add PURL validation or normalization | `domains/purl-resolution.md`, `architecture/layers.md` |
| Enrich CycloneDX SBOM files | `contracts/api-contract.md`, `architecture/layers.md`, `domains/purl-resolution.md`, `domains/web-ui.md` |
| Fix SBOM normalization defects | `domains/sbom-fixing.md`, `contracts/api-contract.md`, `domains/web-ui.md`, `architecture/layers.md` |
| Remove optional SBOM fields (analysis-driven white list) | `domains/sbom-fixing.md`, `contracts/api-contract.md`, `domains/web-ui.md`, `architecture/layers.md`; design: `docs/superpowers/specs/2026-10-29-sbom-fixer-optional-fields-design.md` |
| Add batch PURL resolution | `domains/purl-resolution.md`, `architecture/layers.md` |
| Find a source archive link for a PURL version | `domains/purl-resolution.md`, `contracts/api-contract.md`, `domains/web-ui.md`, `decisions/0009-source-archive-links.md` |
| Change source archive matching, git tags, caching, or archive URLs | `domains/purl-resolution.md`, `architecture/layers.md`, `decisions/0009-source-archive-links.md` |
| Add SBOM file upload UI | `domains/web-ui.md`, `contracts/api-contract.md` |
| Manage database (view, edit, filter, import, export) | `domains/web-ui.md`, `contracts/api-contract.md`, `architecture/layers.md` |
| Back up or restore the full database | `domains/web-ui.md` |
| Back up or restore the source archive cache | `domains/purl-resolution.md`, `domains/web-ui.md` |
| Refactor CSV import/export or storage interface | `architecture/layers.md`, `contracts/api-contract.md` |
| Add application settings | `domains/purl-resolution.md`, `contracts/api-contract.md`, `architecture/layers.md` |
| Add URL validation for cached URLs | `domains/purl-resolution.md`, `architecture/layers.md` |
| Change resolver error handling | `domains/purl-resolution.md`, `architecture/layers.md` |
| Remove unresolved SBOM components | `contracts/api-contract.md`, `domains/purl-resolution.md`, `domains/web-ui.md` |
| Convert SBOM to images list (container list) | `contracts/api-contract.md`, `domains/web-ui.md`, `architecture/layers.md` |
| Add or edit image descriptions in the images list | `contracts/api-contract.md`, `domains/web-ui.md` |
| Add async SBOM enrichment (background jobs) | `contracts/api-contract.md`, `architecture/layers.md` |
| Change job manager configuration (TTL, queue) | `architecture/layers.md`, `domains/purl-resolution.md` |
| Modify DB admin behavior (list, edit, CSV) | `architecture/layers.md`, `contracts/api-contract.md` |
| Add dynamic resolver filter to DB Admin | `architecture/layers.md`, `contracts/api-contract.md`, `domains/web-ui.md` |
| Add or remove columns from resolved_purls table | `domains/purl-resolution.md`, `contracts/api-contract.md`, `architecture/layers.md` |
| Add or change URL validation cache | `architecture/layers.md` |
| Add or change SBOM component ignore patterns | `architecture/layers.md`, `contracts/api-contract.md` |
| Configure resolver retry, rate limit, or log level | `domains/purl-resolution.md`, `contracts/api-contract.md`, `architecture/layers.md` |
| Change logging format, levels, or secret redaction | `architecture/layers.md` |
| View application logs in the web UI | `contracts/api-contract.md`, `architecture/layers.md`, `domains/web-ui.md` |
| Add multilingual support (i18n) | `domains/web-ui.md`, `contracts/api-contract.md`, `architecture/layers.md` |
| Change or troubleshoot `scripts/update.sh` | `architecture/layers.md`, `decisions/0010-update-script-hardening.md` |
| Change or display project version | `decisions/0011-project-versioning.md`, `contracts/api-contract.md`, `domains/web-ui.md`, `architecture/layers.md` |

## Dependency Graph

```
contracts/api-contract.md
        |
        v
domains/purl-resolution.md  ──>  domains/web-ui.md
        |
        v
architecture/layers.md
        |
        v
decisions/0001-purl2repo-as-primary-resolver.md
decisions/0002-postgres-for-resolution-storage.md
decisions/0003-purl-validation-and-normalization.md
decisions/0004-librariesio-as-fallback-resolver.md
decisions/0005-ecosyste-ms-as-fallback-resolver.md
decisions/0006-async-first-resolver-architecture.md
decisions/0007-depsdev-as-fallback-resolver.md
decisions/0008-llm-as-last-resort-resolver.md
decisions/0009-source-archive-links.md
decisions/0010-update-script-hardening.md
decisions/0011-project-versioning.md
```

The API contract depends on the purl-resolution domain definition. The web UI depends on the API contract. Architecture layers provide the structural constraints for all domains. Decisions document the rationale behind architectural choices.

## Directory Listing

```
specs/
├── META.md                          — Rules, templates, glossary
├── INDEX.md                         — This file
├── WORKFLOW.md                      — Agent workflows
├── architecture/
│   └── layers.md                    — Layer hierarchy, import rules, DbAdminService, JobManager, UrlValidationCache, SourceArchiveService, SourceArchiveStorage, LogBuffer, sbom/optional_fields.py, logging and observability
├── domains/
│   ├── purl-resolution.md           — Core resolution capability (sync + async batch + source archive mode)
│   ├── sbom-fixing.md               — SBOM normalization fixes, optional-field removal, stats, issue report
│   └── web-ui.md                    — Browser interface (home + seven tool pages, Vue SPA, Pinia stores, live Logs page via Logs.vue)
├── contracts/
│   └── api-contract.md              — HTTP API contract (including db-admin, settings, jobs, and logs endpoints)
└── decisions/
    ├── _template.md                              — ADR template
    ├── 0001-purl2repo-as-primary-resolver.md     — purl2repo as primary resolver
    ├── 0002-postgres-for-resolution-storage.md   — PostgreSQL for resolution caching
    ├── 0003-purl-validation-and-normalization.md — Application-level PURL validation
    ├── 0004-librariesio-as-fallback-resolver.md  — libraries.io as fallback resolver
    ├── 0005-ecosyste-ms-as-fallback-resolver.md  — ecosyste.ms as fallback resolver
    ├── 0006-async-first-resolver-architecture.md — Async-first resolver architecture
    ├── 0007-depsdev-as-fallback-resolver.md      — deps.dev as fallback resolver
    ├── 0008-llm-as-last-resort-resolver.md       — LLM as last-resort resolver
    ├── 0009-source-archive-links.md              — source archive links (separate table, git ls-remote, deterministic matching)
    ├── 0010-update-script-hardening.md           — safe update/rollback flow
    └── 0011-project-versioning.md                — semver in pyproject.toml, /api/v1/version, build metadata, bump script
```
