# Отказ от ADR: удаление `specs/decisions` и перенос rationale в core-спеки — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Удалить `specs/decisions`, перенести ценное «почему» в `## Design Rationale` внутри core-спек, убрать ADR-механику из правил и скиллов `vibespec-*`.

**Architecture:** Сначала добавляются rationale-блоки в `domains/purl-resolution.md` и `architecture/layers.md`, затем операционное обоснование — в `README.md` и `scripts/update.sh`. После этого скиллы перестают создавать и требовать ADR. Последним шагом меняются правила `specs/`, `CONTEXT.md`, удаляется папка `specs/decisions`, повышается версия.

**Tech Stack:** Markdown, git, bash, pytest, `scripts/check_specs.py`.

**Spec:** `docs/superpowers/specs/2026-12-08-specs-decisions-removal-design.md`

## Global Constraints

- Поведение приложения, API и код не меняются; единственная правка кода — комментарий в `scripts/update.sh`.
- `specs/` остаётся тонкой: rationale — 2–5 строк на тему, без полных списков настроек и пошаговых реализаций.
- Никакого отдельного журнала решений (`decisions-history.md`, `docs/superpowers/archive/decisions/` не создаются).
- После удаления `specs/decisions/` ни один файл в `specs/`, `AGENTS.md`, `CONTEXT.md`, `README.md`, `.agents/skills/` не ссылается на ADR.
- Версия повышается один раз, в последней задаче: `scripts/bump-version.sh patch` (`2.0.0` → `2.0.1`).
- Коммиты локальные, без push.
- Исторические документы в `docs/superpowers/specs/` и `docs/superpowers/plans/` не переписываются: они фиксируют прошлые задачи и могут упоминать ADR.

## Review Focus

- **Ссылки после удаления:** любой оставшийся `specs/decisions/...`, `ADR-00NN` или `Superseded by` в живых файлах = сломанная навигация. Проверка — grep в Task 6.
- **Скиллы воссоздают папку:** если `vibespec-init`/`-create` сохранят ADR-шаги, следующий прогон вернёт `specs/decisions/`. Проверка — grep по `.agents/skills` в Task 6.
- **Rationale противоречит коду:** утверждения про цепочку резолверов, storage, source archive и versioning должны совпадать с текущими `purl-resolution.md`/`layers.md`. Проверка — чтение блоков против существующих разделов в Task 1–2.
- **Дублирование реализаций:** rationale не должен превращаться в копию `Key Files` или `Flow`. Проверка — размер блока и отсутствие имён внутренних функций, кроме уже названных в спеке.
- **Преждевременное удаление:** `specs/decisions` удаляется только в Task 6, после того как rationale и скиллы уже обновлены, чтобы промежуточные состояния оставались связными.

---

### Task 1: Rationale в `domains/purl-resolution.md`

**Files:**
- Modify: `specs/domains/purl-resolution.md` (вставить между `## Description` и `## Key Files`, строка 5/7)

**Interfaces:**
- Consumes: текущее содержание `## Description`, разделы `LLM Web Search`, `Source Archive Resolution`, `Invariants`.
- Produces: раздел `## Design Rationale`, на который ссылаются `META.md`, `WORKFLOW.md` и `vibespec-*` после Task 6.

- [ ] **Step 1: Прочитать текущее начало файла**

Run: `sed -n '1,10p' specs/domains/purl-resolution.md`
Expected: заголовок, `## Description` (один абзац), затем `## Key Files`.

- [ ] **Step 2: Вставить раздел после `## Description`**

Вставить ровно этот блок (одна пустая строка до и после):

```markdown
## Design Rationale

- **Chain composition and order.** `purl2repo` is primary because it returns VCS repository URLs, not download links; `deps.dev` follows as a cheap deterministic fallback with no API key; `ecosyste.ms` broadens coverage; `apk` resolves Alpine packages locally without network; `llm` is last because it is expensive, non-deterministic, and needs external credentials. The first success wins, and every resolver after `purl2repo` is settings-toggleable. Historically, `libraries.io` was removed after its API shut down on 2025-11-30; existing database rows keep their `resolver = "libraries.io"` attribution.
- **Application-level validation and versionless cache keys.** Validation lives in `purl_utils/` so it stays resolver-agnostic; `packageurl-python` provides spec compliance without a custom parser. Cache keys drop version, qualifiers, and subpath so the same package under different versions shares one entry, while resolvers still receive the original PURL because they need full metadata. Rejected: delegating validation to `purl2repo` and a hand-written parser.
- **Source archive design.** Archive results use a separate table keyed by the versioned PURL, which preserves the versionless `resolved_purls` invariants. Tags come from `git ls-remote --tags` rather than the GitHub API because it needs no token and is not limited to 60 requests/hour. Matching is deterministic; an LLM adds no verified match because any selected tag still has to pass the same checks. Deterministic negative outcomes are cached to avoid repeated git and HEAD work, and every archive URL is verified by a redirected HEAD request. Rejected: nullable archive columns in `resolved_purls` and a `(repository_url, version)` key.
```

- [ ] **Step 3: Проверить размещение и отсутствие дублей**

Run: `sed -n '1,14p' specs/domains/purl-resolution.md`
Expected: `## Description` → пустая строка → `## Design Rationale` → пустая строка → `## Key Files`.

Run: `grep -c "^## Design Rationale$" specs/domains/purl-resolution.md`
Expected: `1`.

- [ ] **Step 4: Сверить утверждения с текущим кодом и спекой**

Run: `grep -n "libraries.io\|purl2repo\|deps.dev\|ecosyste.ms\|apk\|llm" specs/domains/purl-resolution.md | head -20`
Expected: упоминания не противоречат блоку; `libraries.io` присутствует только как историческая атрибуция и в `resolver`-инварианте.

- [ ] **Step 5: Commit**

```bash
git add specs/domains/purl-resolution.md
git commit -m "docs(specs): record resolver and source-archive rationale in domain spec"
```

---

### Task 2: Rationale в `architecture/layers.md`

**Files:**
- Modify: `specs/architecture/layers.md` (вставить между `## Import Rules` и `## Layer Responsibilities`, после строки 283)

**Interfaces:**
- Consumes: разделы `## Import Rules`, `### Version Module`, `### Storage Layer`.
- Produces: раздел `## Design Rationale` со storage/async/versioning.

- [ ] **Step 1: Найти точку вставки**

Run: `grep -n "^## Import Rules$\|^## Layer Responsibilities$" specs/architecture/layers.md`
Expected: `## Import Rules` раньше, `## Layer Responsibilities` позже; между ними нет других `##`-разделов.

- [ ] **Step 2: Вставить раздел перед `## Layer Responsibilities`**

```markdown
## Design Rationale

- **Storage.** PostgreSQL with `asyncpg` and a thin `storage/` abstraction is the durable store: the data must survive container restarts, so Redis without persistence was rejected. No ORM is used because the schema is small and the query patterns are few, so SQLAlchemy's mapping overhead is not justified. The in-memory implementation is a deliberate graceful-degradation path, not a production backend. `schema.sql` with `CREATE TABLE IF NOT EXISTS` replaces migration tooling at the current scale.
- **Async-first boundaries.** Synchronous HTTP calls and `time.sleep()` inside async endpoints blocked the FastAPI event loop, so `Resolver.resolve()` is asynchronous, resolvers use `httpx.AsyncClient` and `asyncio.sleep()`, and the synchronous `purl2repo` library runs in `asyncio.to_thread()`.
- **Versioning.** `pyproject.toml` is the single source of truth and `frontend/package.json` is only synchronized. A separate `VERSION` file was rejected as an extra entity; git tags and `setuptools_scm` were rejected because `.git` is absent from the Docker build context and the version must advance with each task rather than each release. The runtime endpoint keeps a bump from requiring a frontend rebuild.
```

- [ ] **Step 3: Проверить структуру**

Run: `grep -n "^## Design Rationale$\|^## Layer Responsibilities$" specs/architecture/layers.md`
Expected: `## Design Rationale` идёт непосредственно перед `## Layer Responsibilities`, оба встречаются один раз.

- [ ] **Step 4: Сверить с существующими разделами**

Run: `sed -n '389,402p' specs/architecture/layers.md`
Expected: `### Config Layer`, `### Version Module` описывают `pyproject.toml` и `SBOM_GIT_SHA`/`SBOM_BUILD_DATE`; rationale не добавляет новых имён функций.

- [ ] **Step 5: Commit**

```bash
git add specs/architecture/layers.md
git commit -m "docs(specs): record storage, async and versioning rationale in architecture spec"
```

---

### Task 3: Обоснование update-flow в `README.md` и `scripts/update.sh`

**Files:**
- Modify: `README.md` (раздел `### Updating`, после абзаца про rollback)
- Modify: `scripts/update.sh` (шапка, после блока `# ---` со описанием скрипта, строки 4–7)

**Interfaces:**
- Consumes: существующее описание поведения `update.sh` в README и шапке скрипта.
- Produces: операционное rationale, заменяющее ADR-0010.

- [ ] **Step 1: Прочитать текущий раздел README**

Run: `sed -n '104,120p' README.md`
Expected: `### Updating`, команды `./scripts/update.sh`, абзац, заканчивающийся `rollback does not rebuild from the worktree.`

- [ ] **Step 2: Добавить абзац «почему» после этого абзаца**

```markdown
The flow is hardened this way because `git pull` is not atomic: an interrupted
update can leave new untracked files and a partially modified tree, and an
automatic `stash pop` cannot tell legitimate local edits from that half-applied
update. Rolling back by retagging the previous image and starting it with
`--no-build` works even when the build context is broken. The script re-executes
itself so a change to the update logic takes effect in the same run, and it
repairs the `searxng/` bind-mount ownership because the container rewrites that
directory to its own user.
```

- [ ] **Step 3: Добавить комментарий в шапку `scripts/update.sh`**

После блока:

```bash
# ------------------------------------------------------------------
# sbom-helper production update script
# Pulls latest code, rebuilds, redeploys with health-check and rollback.
# ------------------------------------------------------------------
```

вставить:

```bash
# Design notes:
# - git pull is not atomic; an interrupted update leaves untracked files and a
#   mixed worktree, so the script fetches first and reconciles deterministically.
# - stash pop cannot distinguish local edits from a half-applied update, so the
#   stash is never auto-popped.
# - Rollback retags the previous image and runs compose with --no-build, so it
#   does not depend on the worktree.
# - The script re-executes itself when an update changes it.
```

- [ ] **Step 4: Проверить синтаксис и размещение**

Run: `bash -n scripts/update.sh`
Expected: без вывода, код возврата `0`.

Run: `grep -n "The flow is hardened this way" README.md; grep -n "Design notes:" scripts/update.sh`
Expected: по одному совпадению в каждом файле.

- [ ] **Step 5: Commit**

```bash
git add README.md scripts/update.sh
git commit -m "docs: record update-script rationale in README and script header"
```

---

### Task 4: Убрать ADR из `vibespec-create`, `vibespec-init` и шаблонов

**Files:**
- Modify: `.agents/skills/vibespec-create/SKILL.md`
- Modify: `.agents/skills/vibespec-init/SKILL.md`
- Modify: `.agents/skills/vibespec-init/assets/meta-template.md`
- Modify: `.agents/skills/vibespec-init/assets/workflow-template.md`
- Delete: `.agents/skills/vibespec-init/assets/adr-template.md`

**Interfaces:**
- Consumes: текущие шаблоны `Design Rationale` из Task 1–2 как пример результата.
- Produces: скиллы создания/инициализации, которые не создают `specs/decisions/`.

- [ ] **Step 1: `vibespec-create/SKILL.md`**

1. В `description` удалить `, or Architecture Decision Record (ADR)`.
2. В Step 1 заменить `Identify which of the 5 spec types` на `Identify which of the 4 spec types`.
3. Удалить строку таблицы: `| **ADR** | New architectural decision | specs/decisions/NNN-slug.md |`.
4. В Step 3 удалить пункт `- ADR files: NNN-kebab-case-slug.md (three-digit sequential number)`.
5. Удалить весь блок от `### ADR (Architecture Decision Record)` до конца `**ADR-specific rules:**` включительно.
6. Добавить после шаблона `### Architecture`:

```markdown
### Design Rationale (subsection, not a separate file)

```markdown
## Design Rationale

- **Decision.** What holds and why the obvious alternative does not fit.
- **Rejected alternative.** What was evaluated and why it loses.
- **Constraint.** What this choice prevents or makes expensive later.
```
```

7. В Step 7 checklist добавить пункт:
   `- [ ] Hard-to-reverse decisions are recorded as a Design Rationale block in the owning core spec, not in a separate file`.

- [ ] **Step 2: `vibespec-init/SKILL.md`**

1. В `description` заменить `domain specs, contracts, architecture docs, ADR template` на `domain specs, contracts, architecture docs`.
2. В Step 3 удалить из схемы:
   `└── decisions/` и `    └── _template.md`.
3. Заменить заголовок и содержание Step 8 на:

```markdown
### Step 8 — Record design rationale

Do not create a `decisions/` directory. For each hard-to-reverse architectural choice
(storage backend, core framework, concurrency model, deployment constraint), add a short
`## Design Rationale` subsection to the domain or architecture spec whose invariants that
choice explains. Keep it to a few bullets: the decision, the rejected alternative, and the
constraint it creates. Update it with the behavior; git history is the chronology.
```

4. В Step 12 удалить строку `  ADRs: N + template` из итогового шаблона.

- [ ] **Step 3: `assets/meta-template.md`**

1. В схеме удалить строки `└── decisions/` и `    └── _template.md`; при необходимости заменить `├── contracts/` на `└── contracts/`.
2. Удалить строку `- ADR files: NNN-kebab-case-slug.md (three-digit number, kebab-case slug)`.
3. Удалить блок `### ADR (decisions/NNN-slug.md)` целиком и заменить его на:

```markdown
### Design Rationale (subsection of a core spec)

```markdown
## Design Rationale

- **Decision.** What is true and why the obvious alternative does not fit.
- **Rejected alternative.** What was evaluated and why it loses.
- **Constraint.** What this choice prevents or makes expensive later.
```
```

4. Пункт `- After making a new architectural decision (create ADR)` заменить на `- After making a hard-to-reverse architectural decision (add a Design Rationale block to the owning core spec)`.
5. Пункт `5. ADRs with Status: Accepted are immutable; create a new ADR to supersede` заменить на `5. Rationale lives with the behavior: update the Design Rationale block in the same commit; never keep a separate decision journal`.

- [ ] **Step 4: `assets/workflow-template.md`**

1. Строку `5. **ADR** — decisions/NNN-slug.md (5 required sections)` удалить; при необходимости перенумеровать оставшиеся пункты.
2. `- After a new architectural decision → create an ADR` заменить на `- After a hard-to-reverse architectural decision → add or update a Design Rationale block in the owning core spec`.
3. `5. **ADRs are immutable** — if Status: Accepted, create a new ADR with a Superseded by link` заменить на `5. **Rationale lives with behavior** — update the Design Rationale block together with the invariant it explains`.
4. `3. **After implementation**: create a new ADR + update affected specs` заменить на `3. **After implementation**: update affected specs and their Design Rationale blocks`.
5. `1. Search in decisions/ — there may already be an ADR` заменить на `1. Search the core specs' ## Design Rationale sections for the existing rationale`.
6. Раздел `## 7. Working with ADRs` вместе с подразделами `### Creating a New ADR` и `### Superseding a Decision` заменить на `## 7. Working with Design Rationale`:

```markdown
## 7. Working with Design Rationale

### Recording a Decision

1. Find the core spec whose invariants the decision explains.
2. Add or update a short `## Design Rationale` bullet: decision, rejected alternative, constraint.
3. Keep it current with the behavior; do not create a separate decisions directory.
```

7. Строку таблицы анти-паттернов `| Edit an accepted ADR | Loses decision history | Create a new ADR with Superseded by |` заменить на `| Keep a separate decision journal | It drifts from behavior and duplicates specs | Record rationale in the owning core spec |`.
8. `3. **Need a new decision** → create ADR → update INDEX.md` заменить на `3. **Need a new decision** → update the Design Rationale block in the owning core spec → update INDEX.md only for a new area`.

- [ ] **Step 5: Удалить ADR-шаблон**

Run: `rm .agents/skills/vibespec-init/assets/adr-template.md`

- [ ] **Step 6: Проверить, что ADR-механики не осталось**

Run: `grep -rn "ADR\|decisions/\|Superseded by" .agents/skills/vibespec-create .agents/skills/vibespec-init`
Expected: пустой вывод.

Run: `test ! -f .agents/skills/vibespec-init/assets/adr-template.md && echo removed`
Expected: `removed`.

- [ ] **Step 7: Commit**

```bash
git add .agents/skills/vibespec-create .agents/skills/vibespec-init
git commit -m "chore(skills): drop ADR creation from vibespec create and init"
```

---

### Task 5: Убрать ADR из `vibespec-update`, `vibespec-consult`, `vibespec-check`

**Files:**
- Modify: `.agents/skills/vibespec-update/SKILL.md`
- Modify: `.agents/skills/vibespec-consult/SKILL.md`
- Modify: `.agents/skills/vibespec-check/SKILL.md`

**Interfaces:**
- Consumes: новые `## Design Rationale` из Task 1–2.
- Produces: скиллы, которые обновляют rationale вместо создания ADR.

- [ ] **Step 1: `vibespec-update/SKILL.md`**

1. Строку `- specs/decisions/ ADRs are immutable history; do not rewrite accepted ADRs.` заменить на `- Hard-to-reverse decisions live as a ## Design Rationale block inside the owning core spec; update that block when the decision's behavior changes.`
2. Step 4 заменить целиком (заголовок `### Step 4 — Handle ADR immutability` и три пункта) на:

```markdown
### Step 4 — Keep design rationale current

If your change alters a hard-to-reverse decision (storage, concurrency model, resolver chain, cache key, external protocol):
- Update the `## Design Rationale` block in the core spec that owns the affected invariants.
- State the new decision, the rejected alternative, and the constraint it creates.
- Do not create a separate decisions file or journal.
```

3. В Step 7 checklist строку `- [ ] ADR immutability was respected (no edits to accepted ADRs except superseding)` заменить на `- [ ] Design Rationale is current for every decision the change touched; no separate decision journal was added`.
4. В таблице Common Mistakes строку `| Editing an accepted ADR | Loses decision history | Create new ADR with Superseded by |` заменить на `| Recording decisions in a separate journal | It drifts from behavior and duplicates specs | Update the Design Rationale block in the owning core spec |`.

- [ ] **Step 2: `vibespec-consult/SKILL.md`**

1. Строку `- Do not re-read historical ADRs unless the decision is directly relevant.` заменить на `- Before changing a hard-to-reverse design, read the `## Design Rationale` block of the relevant core spec; it records the rejected alternatives and constraints.`
2. Строку `- Did you make an architectural decision? → Consider creating an ADR` заменить на `- Did you make a hard-to-reverse architectural decision? → Update or add a `## Design Rationale` block in the owning core spec`.

- [ ] **Step 3: `vibespec-check/SKILL.md`**

1. Строку `- Check core specs and the generated OpenAPI snapshot, not every historical ADR.` заменить на `- Check core specs, each `## Design Rationale` block, and the generated OpenAPI snapshot.`

2. Раздел `### ADR` (от `### ADR` до строки `2. Referenced code/specs in Context/Decision — verify they still exist`) заменить на:

```markdown
### Design Rationale

Rationale is part of the current spec, so it can drift like any other claim:

1. Every decision statement still matches the behavior described elsewhere in the spec and in code.
2. Every rejected alternative still refers to a real option; remove rationales for choices that no longer exist.
3. No rationale duplicates implementation detail or a full flow.
```

- [ ] **Step 4: Проверить**

Run: `grep -rn "ADR\|decisions/\|Superseded by" .agents/skills/vibespec-update .agents/skills/vibespec-consult .agents/skills/vibespec-check`
Expected: пустой вывод.

Run: `grep -rn "Design Rationale" .agents/skills/vibespec-update/SKILL.md .agents/skills/vibespec-consult/SKILL.md .agents/skills/vibespec-check/SKILL.md | wc -l`
Expected: не меньше `7`.

- [ ] **Step 5: Commit**

```bash
git add .agents/skills/vibespec-update .agents/skills/vibespec-consult .agents/skills/vibespec-check
git commit -m "chore(skills): replace ADR workflow with design rationale updates"
```

---

### Task 6: Правила `specs/`, `CONTEXT.md`, удаление папки, версия и полная проверка

**Files:**
- Modify: `specs/META.md`
- Modify: `specs/WORKFLOW.md`
- Modify: `specs/INDEX.md`
- Modify: `CONTEXT.md` (статья «Версия проекта», строка 92)
- Delete: `specs/decisions/` (10 ADR + `README.md` + `_template.md`)
- Modify: `pyproject.toml`, `frontend/package.json` (через `scripts/bump-version.sh patch`)

**Interfaces:**
- Consumes: `## Design Rationale` из Task 1–2; скиллы из Task 4–5.
- Produces: согласованную документацию без ADR и версию `2.0.1`.

- [ ] **Step 1: `specs/META.md`**

1. В Scope строку `- история трудно обратимых решений (ADR).` заменить на `- краткое обоснование трудно обратимых решений (Design Rationale) внутри core-спеки.`
2. В Layout удалить блок:
   ```
   └── decisions/
       ├── README.md
       ├── _template.md
       └── NNN-*.md
   ```
   и заменить `├── domains/` на `└── domains/`.
3. В Rules строку `- **ADRs are immutable** — create a new ADR to supersede. Do not rewrite accepted decisions.` заменить на `- **Rationale lives with behavior** — record a hard-to-reverse decision as a short `## Design Rationale` block inside the core spec it constrains and update it in the same commit as the behavior. Keep no separate decision journal; git history is the chronology.`
4. В Templates удалить блок `### ADR` с четырьмя пунктами и заменить его на:

```markdown
### Design Rationale (subsection of a core spec)

- Decision
- Rejected alternative
- Constraint
```

- [ ] **Step 2: `specs/WORKFLOW.md`**

1. В When to Read добавить пункт после строки про SBOM fixing:
   `- изменение трудно обратимого решения → раздел `## Design Rationale` в затронутой core-спеке;`
2. В таблицу Spec Impact добавить строку после строки про конфигурацию:
   `| Трудно обратимое архитектурное решение | `## Design Rationale` в затронутой core-спеке |`
3. В Review Checklist строку `- [ ] ADR не переписан; при необходимости создан новый.` заменить на `- [ ] Design Rationale обновлён, если решение менялось; отдельного журнала решений нет.`

- [ ] **Step 3: `specs/INDEX.md`**

1. Удалить строку `| История решений | decisions/README.md |`.
2. Строку `- ADR — историческая запись. Актуальное поведение ищи в core-спеках, а не в ADR.` заменить на `- Актуальное поведение и его обоснование живут в core-спеках; хронология решений — в git-истории.`

- [ ] **Step 4: `CONTEXT.md`**

Строку `Решение и правило повышения описаны в `specs/decisions/0011-project-versioning.md`.` заменить на `Правило повышения описано в `AGENTS.md`; краткое обоснование выбора — в `specs/architecture/layers.md`.`.

- [ ] **Step 5: Удалить папку ADR**

Run: `git rm -r specs/decisions`
Expected: удалены 12 файлов (`0001`, `0002`, `0003`, `0006`–`0012`, `README.md`, `_template.md`).

- [ ] **Step 6: Проверить отсутствие ссылок на ADR в живых файлах**

Run:

```bash
grep -rn "specs/decisions\|ADR-0\|Superseded by\|decisions/README" \
  specs AGENTS.md CONTEXT.md README.md .agents/skills scripts || echo "no references"
```

Expected: `no references`.

Run: `test ! -d specs/decisions && echo "decisions removed"`
Expected: `decisions removed`.

Run: `grep -rn "Design Rationale" specs | wc -l`
Expected: не меньше `4` (META, WORKFLOW, INDEX, плюс два блока = больше).

- [ ] **Step 7: Повысить версию**

```bash
./scripts/bump-version.sh patch
```

- [ ] **Step 8: Проверить версию**

Run: `grep -n '^version = ' pyproject.toml; grep -n '"version"' frontend/package.json`
Expected: `version = "2.0.1"` и `"version": "2.0.1"`.

- [ ] **Step 9: Полная проверка**

Run: `.venv/bin/python scripts/check_specs.py`
Expected: успешное завершение, OpenAPI snapshot совпадает.

Run: `.venv/bin/python -m pytest -q`
Expected: быстрый прогон проходит; e2e пропущены по маркеру.

Run: `.venv/bin/python -m pytest -q --run-e2e`
Expected: e2e либо проходят, либо пропускаются (`skip`) из-за недоступной сети/Docker; падений нет. Если e2e пропущены, зафиксировать причину в отчёте задачи.

- [ ] **Step 10: Проверить итоговое состояние git**

Run: `git status --short`
Expected: только `specs/`, `CONTEXT.md`, `pyproject.toml`, `frontend/package.json` и удалённые файлы `specs/decisions/`; посторонних изменений нет.

- [ ] **Step 11: Commit**

```bash
git add specs CONTEXT.md pyproject.toml frontend/package.json
git commit -m "docs(specs): remove ADR directory and move rationale into core specs"
```

---

## Итоговая проверка после всех задач

- [ ] `test ! -d specs/decisions` — папка отсутствует.
- [ ] `grep -rn "specs/decisions\|ADR-\|Superseded by" specs AGENTS.md CONTEXT.md README.md .agents/skills scripts` — пусто.
- [ ] `grep -rn "^## Design Rationale$" specs` — ровно два раздела (`purl-resolution.md`, `layers.md`).
- [ ] `git log --oneline -6` — шесть осмысленных локальных коммитов, верхний содержит `2.0.1`.
- [ ] `.venv/bin/python scripts/check_specs.py` и `.venv/bin/python -m pytest -q` — зелёные; `.venv/bin/python -m pytest -q --run-e2e` — без падений (skip допустим без сети/Docker).
