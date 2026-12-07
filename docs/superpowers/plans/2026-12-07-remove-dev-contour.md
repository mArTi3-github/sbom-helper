# Remove Dev Contour Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Удалить dev-контур и оставить единственную prod-конфигурацию: один образ, один способ запуска, без `docker-compose.override.yml`, стадии `dev` и `BUILD_TARGET`.

**Architecture:** Удаляем локальный (уже не отслеживаемый git) override, убираем стадию `dev` из `Dockerfile` и `build.target` из `docker-compose.yml`. README и `specs/architecture/layers.md` приводим к единому поведению. Проверяем пересборкой prod-образа, пересозданием стека, healthcheck и полным набором тестов.

**Tech Stack:** Docker, Docker Compose, Python 3.12, Node 20, pytest, vitest.

**Spec:** `docs/superpowers/specs/2026-12-07-remove-dev-contour-design.md`

## Global Constraints

- Работать в текущем checkout в ветке `main`; worktree не создавать.
- Не трогать посторонние изменения в worktree: `AGENTS.md`, `pyproject.toml`, `tests/conftest.py`, `tests/e2e/test_ecosystems.py`, `tests/e2e/test_postgres.py` уже изменены и не относятся к задаче.
- Сохранить extra `[dev]` в `pyproject.toml`: он нужен для хостового `.venv` и тестов.
- Не переписывать исторические документы: `docs/superpowers/plans/`, `docs/superpowers/specs/` прошлых дат, `.misc/[old]/`, `.kilo/worktrees/`.
- Не менять `scripts/update.sh`: он уже использует `docker compose -f docker-compose.yml` и prod-стадию.
- Не удалять данные: `docker compose down` выполнять без `-v`; `./data` и volume `pgdata` сохраняются.
- Python-команды запускать через `.venv/bin/python`; frontend-команды — через `npm --prefix frontend`.
- Коммитить только файлы этой задачи явным `git add <path>`.
- Сообщения коммитов — в стиле репозитория (Conventional Commits, английский).

## Review Focus

- Свежий clone без override: `docker compose up -d --build` должен собрать prod-стадию и поднять рабочий UI.
- Локальный устаревший override: файла быть не должно, иначе вернутся `--reload` и монтирование `./src`.
- Существующие данные: пересоздание контейнера не должно терять `./data` и volume `pgdata`.
- Содержимое образа: в `Cmd` нет `--reload`, пакет установлен не editable, `pytest` в runtime-образе отсутствует.
- Документация и specs: не обещают hot-reload и не упоминают dev-контур как штатный.

---

### Task 1: Удалить dev override и `BUILD_TARGET`

**Files:**
- Delete: `docker-compose.override.yml` (untracked, ignored)
- Modify: `.gitignore:13`
- Modify: `docker-compose.yml:7-8`
- Add: `docs/superpowers/specs/2026-12-07-remove-dev-contour-design.md` (уже создан и утверждён)
- Add: `docs/superpowers/plans/2026-12-07-remove-dev-contour.md` (этот план)

**Interfaces:**
- Consumes: утверждённый дизайн из spec.
- Produces: на диске нет `docker-compose.override.yml`; `.gitignore` не игнорирует его; `docker-compose.yml` собирает финальную стадию без `target`.

- [ ] **Step 1: Удалить локальный override**

```bash
rm -f docker-compose.override.yml
test ! -e docker-compose.override.yml
```

Ожидается: команда `test` завершается успешно, файла нет.

- [ ] **Step 2: Убрать строку из `.gitignore`**

Удалить строку `docker-compose.override.yml` (строка 13). После правки рядом должны остаться `.misc/architechture_analysis_results/`, `backups/`, `.env`.

- [ ] **Step 3: Убрать `build.target` из `docker-compose.yml`**

Было:

```yaml
    build:
      context: .
      target: ${BUILD_TARGET:-prod}
    image: sbom-helper:latest
```

Стало:

```yaml
    build:
      context: .
    image: sbom-helper:latest
```

- [ ] **Step 4: Проверить compose и отсутствие ссылок**

```bash
test ! -e docker-compose.override.yml
! grep -q "docker-compose.override" .gitignore
docker compose config --services
docker compose config | grep -n "target:" || true
```

Ожидается: `db`, `searxng`, `app`; вывод `grep` пуст (кроме строки с `target` внутри значений, если она появится — разобраться).

- [ ] **Step 5: Закоммитить дизайн, план и конфигурацию**

```bash
git add .gitignore docker-compose.yml \
  docs/superpowers/specs/2026-12-07-remove-dev-contour-design.md \
  docs/superpowers/plans/2026-12-07-remove-dev-contour.md
git commit -m "chore(docker): remove dev compose contour"
```

Ожидается: коммит содержит четыре файла; `docker-compose.override.yml` в коммит не попадает, потому что не отслеживается.

---

### Task 2: Удалить стадию `dev` из Dockerfile

**Files:**
- Modify: `Dockerfile:9-38`

**Interfaces:**
- Consumes: Task 1 (override удалён, Compose больше не задаёт `target`).
- Produces: `Dockerfile` содержит только `frontend-build` и `prod`; финальная стадия — `prod`; образ не содержит `--reload`, editable-install и `[dev]`-зависимостей.

- [ ] **Step 1: Удалить стадию `dev`**

Удалить блок от `FROM python:3.12-slim AS dev` (строка 9) до конца dev-стадии включительно:

```dockerfile
CMD ["uvicorn", "purl_resolver.main:app", "--host", "0.0.0.0", "--port", "8443", \
     "--ssl-keyfile", "/app/ssl/server.key", "--ssl-certfile", "/app/ssl/server.crt", "--reload"]
```

Не менять содержимое стадии `prod`. В файле должны остаться `frontend-build` и `prod`, между стадиями — пустая строка.

- [ ] **Step 2: Проверить, что dev-специфика исчезла**

```bash
grep -n -E "AS dev|--reload|\[dev\]" Dockerfile || true
```

Ожидается: пустой вывод.

- [ ] **Step 3: Собрать образ**

```bash
docker compose build app
```

Ожидается: сборка завершается успешно (exit 0), тег `sbom-helper:latest` обновлён. Сборка может занять несколько минут.

- [ ] **Step 4: Проверить содержимое образа**

```bash
docker image inspect sbom-helper:latest --format '{{json .Config.Cmd}}'
docker run --rm --entrypoint python sbom-helper:latest -c "import purl_resolver, pathlib; print(pathlib.Path(purl_resolver.__file__).resolve())"
docker run --rm --entrypoint python sbom-helper:latest -c "import pytest" || true
```

Ожидается:
- `Cmd` — массив uvicorn без `--reload`;
- путь к `purl_resolver` — `/usr/local/lib/python3.12/site-packages/purl_resolver/...`, не `/app/src`;
- импорт `pytest` падает с `ModuleNotFoundError: No module named 'pytest'`.

- [ ] **Step 5: Закоммитить Dockerfile**

```bash
git add Dockerfile
git commit -m "build(docker): drop dev stage"
```

---

### Task 3: Обновить README

**Files:**
- Modify: `README.md:287-302`

**Interfaces:**
- Consumes: Task 1-2 (единственная prod-конфигурация).
- Produces: README описывает только один способ запуска и пересборки; нет раздела «Dev Stand Deployment» и обещаний hot-reload.

- [ ] **Step 1: Заменить раздел «Dev Stand Deployment»**

Удалить раздел `## Dev Stand Deployment` целиком и вставить на его место:

````markdown
## Rebuilding after source changes

The runtime image contains both the backend and the built frontend. After
changing `src/` or `frontend/`, rebuild and restart the stack:

```bash
docker compose up -d --build
```

`frontend/` is compiled inside the image, so no separate frontend build is
required. `scripts/update.sh` performs the same rebuild for deployed instances.
````

- [ ] **Step 2: Проверить отсутствие dev-обещаний**

```bash
grep -n -i -E "Dev Stand|hot-reload|hot reload|docker-compose\.override|mounted as a volume|dev mode" README.md || true
```

Ожидается: пустой вывод.

- [ ] **Step 3: Просмотреть diff**

```bash
git diff -- README.md
```

Ожидается: удалён старый раздел, добавлен короткий раздел о `docker compose up -d --build`; других изменений нет.

- [ ] **Step 4: Закоммитить README**

```bash
git add README.md
git commit -m "docs(readme): document single deployment configuration"
```

---

### Task 4: Пересоздать стек и проверить runtime

**Files:** нет (операционная проверка, коммита нет).

**Interfaces:**
- Consumes: Task 1-3 (override удалён, образ собран из prod-стадии, README актуален).
- Produces: работающий prod-подобный контейнер; подтверждение, что нет `--reload`, нет монтирования `./src` и `./frontend/dist`, данные сохранены.

- [ ] **Step 1: Зафиксировать данные и остановить текущий dev-стек**

```bash
docker compose exec -T db psql -U sbom -d sbom -tAc "select count(*) from resolved_purls" | tee /tmp/purl_count_before
docker compose down
```

Не использовать `-v`. Ожидается: счётчик строк выведен; контейнеры и сеть удалены, volume `pgdata` и `./data` остаются.

- [ ] **Step 2: Собрать и запустить**

```bash
docker compose up -d --build --wait --wait-timeout 180
```

Ожидается: команда завершается успешно, все сервисы запущены; `app` становится `healthy`.

- [ ] **Step 3: Проверить конфигурацию контейнера и сохранность данных**

```bash
docker compose ps
docker inspect sbom-helper --format '{{json .Config.Cmd}}'
docker inspect sbom-helper --format '{{range .Mounts}}{{println .Destination}}{{end}}'
docker compose exec -T db psql -U sbom -d sbom -tAc "select count(*) from resolved_purls" | tee /tmp/purl_count_after
diff /tmp/purl_count_before /tmp/purl_count_after
```

Ожидается:
- все три сервиса `Up`, `app` — `healthy`;
- `Cmd` без `--reload`;
- среди mount points только `/app/data`; `/app/src` и `/app/frontend/dist` отсутствуют;
- `diff` пуст: число строк в `resolved_purls` не изменилось.

- [ ] **Step 4: Проверить здоровье и UI**

```bash
curl -sk -o /dev/null -w '%{http_code}\n' https://localhost:8443/health
curl -sk -o /dev/null -w '%{http_code}\n' https://localhost:8443/
```

Ожидается: `200` для обоих запросов.

- [ ] **Step 5: Прогнать полный набор проверок**

```bash
.venv/bin/python -m pytest -q
npm --prefix frontend run test
npm --prefix frontend run build
```

Ожидается: pytest завершается с `passed` (e2e по умолчанию пропущены), frontend-тесты проходят, сборка фронтенда успешна.

При падении любой проверки остановиться и сообщить о проблеме; не вносить несвязанные правки.

---

### Task 5: Обновить спецификацию архитектуры

**Files:**
- Modify: `specs/architecture/layers.md:539-553` (разделы Build Strategy и Docker Compose)

**Interfaces:**
- Consumes: Task 1-4 (код и runtime приведены к одной конфигурации).
- Produces: актуальная spec без описания dev-стадии, override и frontend hot-reload.

- [ ] **Step 1: Загрузить skill `vibespec-update` и следовать его процессу**

Использовать skill `vibespec-update` для правки `specs/architecture/layers.md`: сохранить формат, проверить cross-references и актуальность `specs/INDEX.md`.

- [ ] **Step 2: Обновить Build Strategy**

Заменить блок:

```markdown
Multi-stage Dockerfile:
- **frontend-build stage**: ...
- **dev stage**: ...
- **prod stage**: ...
```

на:

```markdown
Multi-stage Dockerfile with a single runtime stage:
- **frontend-build stage**: `node:20-alpine` — `npm ci` + `npm run build` to produce `frontend/dist/`
- **prod stage**: `python:3.12-slim`, non-editable install, `app` user (UID 1001), HEALTHCHECK configured; copies built frontend from `frontend-build` stage
```

- [ ] **Step 3: Удалить override и frontend hot-reload из Docker Compose**

Удалить пункты:

```markdown
- `docker-compose.override.yml` (auto-merged by Compose) mounts `./src` for Python hot-reload ...
- Frontend development: `cd frontend && npm run build -- --watch` ...
```

Добавить после пункта про `searxng/settings.yml`:

```markdown
- `docker-compose.yml` is the only Compose file; there is no auto-merged override.
  `docker compose up` builds the final `prod` stage.
```

- [ ] **Step 4: Уточнить Security**

Заменить `Production container runs as non-root user (UID 1001)` на:

```markdown
- The runtime container runs as non-root user (UID 1001)
```

- [ ] **Step 5: Проверить spec**

```bash
grep -n -E "dev stage|docker-compose\.override|BUILD_TARGET|hot-reload|frontend development" specs/architecture/layers.md || true
grep -n "single runtime stage" specs/architecture/layers.md
grep -n "docker-compose.yml.*only Compose file" specs/architecture/layers.md
git diff -- specs/architecture/layers.md specs/INDEX.md
```

Ожидается: первый `grep` пуст; второй и третий находят новые строки; `INDEX.md` не изменился (ссылка на `layers.md` остаётся актуальной).

- [ ] **Step 6: Закоммитить spec**

```bash
git add specs/architecture/layers.md
git commit -m "docs(specs): describe single deployment configuration"
```

---

## Final Verification

- [ ] **Step 1: Проверить историю и статус**

```bash
git log --oneline -6
git status --short
```

Ожидается: четыре коммита задачи (Task 1, 2, 3, 5); в `git status` остаются только ранее существовавшие изменения `AGENTS.md`, `pyproject.toml`, `tests/conftest.py`, `tests/e2e/test_ecosystems.py`, `tests/e2e/test_postgres.py`.

- [ ] **Step 2: Проверить, что dev-специфика не осталась в актуальных файлах**

```bash
grep -rn --exclude-dir=.git --exclude-dir=.venv --exclude-dir=node_modules \
  --exclude-dir=.kilo --exclude-dir=.superpowers --exclude-dir='[old]' \
  -E "BUILD_TARGET|docker-compose\.override|AS dev|--reload" \
  Dockerfile docker-compose.yml README.md specs || true
```

Ожидается: пустой вывод. Исторические `docs/superpowers/` намеренно исключены.

- [ ] **Step 3: Убедиться, что runtime остаётся prod-подобным**

```bash
docker compose ps
docker inspect sbom-helper --format '{{json .Config.Cmd}}'
```

Ожидается: `app` healthy; `Cmd` без `--reload`.
