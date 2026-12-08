# Architecture Decision Records

ADRs are immutable historical records. They explain why a decision was made; they are not a description of current behavior. Current contracts and invariants live in the core specs.

## Current decisions

| ADR | Topic |
|---|---|
| [`0001`](./0001-purl2repo-as-primary-resolver.md) | purl2repo as the primary resolver |
| [`0002`](./0002-postgres-for-resolution-storage.md) | PostgreSQL for resolution storage |
| [`0003`](./0003-purl-validation-and-normalization.md) | Application-level PURL validation and normalized cache keys |
| [`0006`](./0006-async-first-resolver-architecture.md) | Async-first resolver architecture |
| [`0007`](./0007-depsdev-as-fallback-resolver.md) | deps.dev as a fallback resolver and current chain position |
| [`0008`](./0008-llm-as-last-resort-resolver.md) | LLM as the last-resort resolver |
| [`0009`](./0009-source-archive-links.md) | Source archive links for PURL versions |
| [`0010`](./0010-update-script-hardening.md) | Safe update and rollback flow |
| [`0011`](./0011-project-versioning.md) | Project versioning and build metadata |
| [`0012`](./0012-remove-librariesio-resolver.md) | Remove the libraries.io resolver |

## Removed historical decisions

- `0004-librariesio-as-fallback-resolver.md` and `0005-ecosyste-ms-as-fallback-resolver.md` were removed as superseded: their synchronous implementation details are covered by ADR-0006, and their resolver-chain order is covered by ADR-0007 and [`domains/purl-resolution.md`](../domains/purl-resolution.md). The original files remain in git history.
- ADR-0012 removed `libraries.io` from the chain without superseding ADR-0006/0007/0008; their core decisions remain valid.

## Rules

- Accepted ADRs are never rewritten. To change a decision, create a new ADR and mark the old one `Superseded by [NNN](./NNN-slug.md)`.
- Add an ADR only for a decision that is hard to reverse or surprising. A task that only follows an existing decision does not need a new ADR.
- Do not update ADRs after every task. Update the core specs instead.
