# ADR-0012: Remove the libraries.io resolver

## Context

The libraries.io API was shut down on 30 November. API keys no longer work, so
`LibrariesIoResolver` cannot resolve anything and adds no value. The resolver,
its registration in the chain, its settings, and its UI are dead external
dependency code and technical debt.

## Decision

Remove `LibrariesIoResolver` entirely:

- the resolver implementation and its registration in
  `build_resolvers()`;
- the libraries.io settings fields and their validation in the settings
  route;
- the libraries.io UI (resolver card) and its API contract fields;
- the dedicated resolver/integration tests;
- the current spec mentions of the resolver and its `"libraries.io"` resolver
  value.

Historical DB records and the older ADRs/documents are left untouched:
records with `resolver = "libraries.io"` remain valid and listable, and
ADR-0006/0007/0008 keep their original wording without being superseded.

## Rationale

- The upstream service is gone, so the resolver is a dead external dependency
  that only adds latency and maintenance cost.
- Removal is safe: Pydantic's extra-ignore behavior means existing
  `settings.json` files that still contain librariesio fields continue to
  load, and historical rows are never rewritten.
- Keeping old ADRs immutable preserves the historical record; this ADR records
  the removal without rewriting them.

## Consequences

- The resolver chain becomes shorter: `purl2repo → deps.dev → ecosyste.ms →
  apk → llm`.
- The settings and API contract fields for libraries.io are removed (a
  breaking contract change, so the version is raised as `major`).
- Historical DB rows keep their `resolver = "libraries.io"` attribution and
  remain listable; new records with this value are no longer created.
