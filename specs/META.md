# sbom-helper — Specification System

`specs/` — короткая документация о контрактах, границах и инвариантах. Она помогает агенту и разработчику быстро понять ограничения системы. Детали реализации здесь не дублируются.

## Scope

В specs попадает только то, что нельзя надёжно вывести из кода:

- публичные контракты и их семантика;
- границы слоёв и правила импорта;
- инварианты, которые код обязан сохранять;
- конфигурация, меняющая публичное поведение;
- краткое обоснование трудно обратимых решений (Design Rationale) внутри core-спеки.

Не попадает: типы и поля (для API — OpenAPI), реализации алгоритмов, полные списки файлов, пошаговые flow, которые видны в коде.

## Layout

```
specs/
├── INDEX.md
├── META.md
├── WORKFLOW.md
├── architecture/layers.md
├── contracts/
│   ├── openapi.json          # generated from FastAPI; do not edit
│   └── api-behavior.md       # cross-endpoint semantics, errors, jobs, SSE
└── domains/
    ├── purl-resolution.md
    ├── web-ui.md
    └── sbom-fixing.md
```

## Rules

- **API shape** — generated `contracts/openapi.json`; do not hand-edit it.
- **API semantics** — `contracts/api-behavior.md` for cross-endpoint rules, errors, jobs and SSE.
- **Domain docs** — invariants, boundaries, configuration only; no copies of code types or full flows.
- **Mandatory update** — every task ends with a spec impact check and an update of the affected core files in the same commit as the code. If no core contract changed, record `specs: no change`; do not create a docs-only commit.
- **No changelog** — update in place; git history is the changelog.
- **Rationale lives with behavior** — record a hard-to-reverse decision as a short `## Design Rationale` block inside the core spec it constrains and update it in the same commit as the behavior. Keep no separate decision journal; git history is the chronology.
- **INDEX is a routing table** — no file inventory, no dependency graph, no directory listing.
- **Cross-references must resolve** — verify paths before finishing.
- **Periodic check** — run a spec consistency check before a release, not after every task.

## Templates

### Domain spec

- Purpose
- Invariants
- Configuration
- Related code (paths only)
- Design Rationale (only when a hard-to-reverse decision explains the domain)

### API behavior

- Participants and base URL
- Cross-endpoint rules
- Error policy
- Jobs and SSE
- Breaking change checklist

### Design Rationale (subsection of a core spec)

- Decision
- Rejected alternative
- Constraint
