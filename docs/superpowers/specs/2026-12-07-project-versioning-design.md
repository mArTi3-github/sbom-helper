# Версионирование sbom-helper: semver, отображение в UI и рост на каждую задачу

## Intent / Зачем

Проекту нужна система версионирования, которая решает две задачи:

1. **Понимать, что реально развёрнуто и с какой сборкой пришёл баг-репорт.**
   Нужен номер версии, видимый в интерфейсе, плюс git-sha и дата сборки как
   дополнительная информация о конкретном развёрнутом образе.
2. **Внутренний учёт прогресса.** Версия должна расти с каждой задачей по
   улучшению проекта, чтобы по номеру было видно движение вперёд.

Сейчас версия фактически не ведётся: в `pyproject.toml` стоит `0.1.0`, во
`frontend/package.json` — `0.0.0` (нигде не используется), в UI версии нет, и
процесса повышения версии тоже нет. У проекта длинная история развития, поэтому
отсчёт начинается не с `0.1.0`, а с **`1.0.0`**: это базовая версия, которую
получает данная задача.

## Goals / Non-goals / Anti-goals

**Goals**

- Единый источник истины версии — `pyproject.toml` (`[project] version`).
- Semver-версия отображается в веб-интерфейсе (футер) вместе с git-sha и датой
  сборки, когда они доступны.
- Бэкенд отдаёт версию в рантайме через HTTP; фронтенд читает её в рантайме,
  поэтому смена версии не требует пересборки фронтенда.
- Есть скрипт повышения версии и зафиксированное правило выбора уровня
  (`major`/`minor`/`patch`), задокументированное в `AGENTS.md`.
- Build-метаданные (git-sha, дата сборки) прокидываются при сборке Docker-образа
  через `update.sh`, потому что `.git` недоступен внутри контейнера.
- Изменение покрыто тестами бэкенда, фронтенда и скриптов; обновлены `specs/`
  и ADR.

**Non-goals**

- Git-теги, релизный workflow, `setuptools_scm`, CI-автоматика, генерация
  changelog.
- Отдельная версия для каждого контейнера (`db`, `searxng`) или сервиса.
- Версионирование API/URL-ов (`/api/v1` уже фиксирован).
- Отображение версии где-либо, кроме футера (главная, логи, заголовок окна и т.п.
  не трогаем).
- Авторизация/защита endpoint'а версии: он публичный, как `/health`.

**Anti-goals**

- Не ломать Docker HEALTHCHECK: ответ `/health` остаётся прежним.
- Не создавать второй источник истины: во фронтенде версия не хардкодится.
- Не требовать пересборки фронтенда при смене версии.
- Не ломать деплой и rollback, если build-метаданные недоступны (пустые
  значения допустимы).
- Не «раздувать» футер: техническая информация должна оставаться компактной.

## Constraints

- `.dockerignore` исключает `.git`, а `scripts/update.sh` вызывает
  `docker compose up -d --build` без build-args. Значит git-sha/дату нельзя
  прочитать из истории внутри контейнера — их нужно прокинуть из хоста через
  `build.args` в `docker-compose.yml` и экспорт переменных окружения в
  `update.sh`.
- Docker образ собирается как `pip install .` из `pyproject.toml`, поэтому
  `importlib.metadata.version("sbom-helper")` в контейнере отражает версию пакета.
- SPA отдаётся тем же бэкендом (`/app/frontend/dist`), запросы фронтенда идут
  относительными URL через `apiFetch` (`frontend/src/api/client.ts`).
- Интерфейс двуязычный (en/ru), новые пользовательские строки добавляются в оба
  файла локалей.
- Python 3.11+, `from __future__ import annotations`, `ruff` (строки ≤ 100);
  фронтенд — Vue 3 + Pinia + vitest.
- Версия деплоится из `origin/main` через `update.sh`, поэтому повышение версии
  должно быть закоммичено в задаче.
- `update.sh` покрыт тестами с docker-заглушкой (`tests/test_update_script.py`),
  изменение не должно их ломать.

## Approaches

Рассматривались три способа хранить единый источник версии; выбран первый.

1. **`pyproject.toml` как источник — выбрано.** Это уже каноническое место для
   Python-пакета, оно используется упаковкой. Бэкенд читает версию из файла в
   рантайме (метаданные дистрибутива — лишь фолбэк, они отстают после bump),
   отдаёт её по HTTP, фронтенд читает в рантайме — один источник истины, без
   пересборки фронта под версию.
2. **Отдельный `VERSION` в корне репозитория.** Явный и language-agnostic, но
   добавляет новую сущность и склейку с setuptools/`pyproject`; для одного
   Python-пакета выгоды не даёт. Оправдан, только если появятся другие артефакты,
   делящие ту же версию.
3. **Git-теги / `git describe` / `setuptools_scm`.** Не подходит: версия была бы
   привязана к релизу, а не к задаче; пришлось бы тегировать каждую задачу; `.git`
   отсутствует в Docker-контексте. Не соответствует требованию «растёт на каждую
   задачу».

## Как устроено (решённые решения)

### 1. Единый источник версии

- Источник истины — `[project] version` в `pyproject.toml`. В рамках этой задачи
  там ставится `1.0.0`.
- `frontend/package.json` не читается приложением; скрипт повышения версии
  синхронизирует его значение с `pyproject.toml`, чтобы не оставлять «мёртвую»
  рассинхронизированную версию. Авторитетным считается только `pyproject.toml`.

### 2. Бэкенд: чтение версии и build-метаданных

Новый модуль `src/purl_resolver/version.py`:

- `get_app_version() -> str` — **сначала** читает `[project] version` из
  `pyproject.toml` через `tomllib`, и только при его отсутствии/ошибке фолбэк —
  `importlib.metadata.version("sbom-helper")`. Приоритет файла важен: метаданные
  установленного дистрибутива фиксируются в момент `pip install` и после
  `bump-version.sh` локально отстают (editable `.venv` показывает старую версию),
  а `pyproject.toml` — источник истины. Путь к файлу:
  `Path(__file__).resolve().parents[2] / "pyproject.toml"` (работает и в
  контейнере `/app/pyproject.toml`, и локально из корня репозитория при
  `src/`-layout). Проверяется один раз за процесс и кешируется.
- `get_git_sha() -> str | None` — значение `SBOM_GIT_SHA`; пустая строка → `None`.
- `get_build_date() -> str | None` — значение `SBOM_BUILD_DATE`; пустая строка →
  `None`.
- `get_build_info() -> dict[str, str | None]` — собирает `version`, `git_sha`,
  `build_date`.

Новый роут `src/purl_resolver/routes/version.py`:

- `GET /api/v1/version` → JSON
  `{"version": "1.0.0", "git_sha": "abc1234…" | null, "build_date": "2026-12-07T…Z" | null}`.
- Роут регистрируется в `src/purl_resolver/router.py`.
- `/health` не меняется (его использует HEALTHCHECK).

### 3. Прокидывание build-метаданных при сборке

- `Dockerfile`, prod-стадия: `ARG GIT_SHA=""`, `ARG BUILD_DATE=""`,
  `ENV SBOM_GIT_SHA=$GIT_SHA`, `ENV SBOM_BUILD_DATE=$BUILD_DATE`.
- `docker-compose.yml`, сервис `app.build.args`:
  `GIT_SHA: ${GIT_SHA:-}`, `BUILD_DATE: ${BUILD_DATE:-}`.
- `scripts/update.sh`: после reconcile git и перед
  `docker compose … up -d --build` выполняет
  `export GIT_SHA="$(git rev-parse HEAD)"` и
  `export BUILD_DATE="$(date -u +%Y-%m-%dT%H:%M:%SZ)"`, логирует их вместе с
  деплоем. Compose подставляет их в build-args.
- Если переменные не заданы (ручной `docker compose up` без `update.sh`), поля
  равны `null`, приложение продолжает работать, версия всё равно показывается.

### 4. Отображение в UI

- Новый `frontend/src/api/version.ts`: `getVersion(): Promise<VersionInfo>` через
  `apiFetch` на `/api/v1/version`; тип `VersionInfo = { version: string;
  git_sha: string | null; build_date: string | null }`.
- Новый компонент `frontend/src/components/AppVersion.vue`: при монтировании
  запрашивает версию и рендерит в футере компактную строку:
  `v1.0.0 · abc1234 · 2026-12-07`
  (sha — первые 7 символов; дата — часть `YYYY-MM-DD` из ISO; отсутствующие поля
  опускаются). При ошибке запроса компонент не рендерит ничего и не ломает футер.
- Компонент вставляется в существующий футер `frontend/src/App.vue` после ссылки
  на GitHub. Полный ISO build-date можно показать в `title`.
- Текст версии технический и не требует перевода; для подписи/tooltip добавить
  ключ `common.appVersion` (`"Application version"` / `"Версия приложения"`) в оба
  файла локалей.

### 5. Правило повышения версии и процесс

Новый `scripts/bump-version.sh <patch|minor|major>`:

- Проверяет аргумент; читает текущую версию из `pyproject.toml`; вычисляет
  следующую по semver; записывает в `pyproject.toml` и синхронизирует
  `frontend/package.json`; печатает `old → new` и напоминание включить изменение
  в коммит задачи. Скрипт **не** коммитит и не делает push.
- При неверном аргументе или неразборчивой текущей версии завершается с ошибкой.

Правило (фиксируется в `AGENTS.md`):

- ломающее изменение поведения/контракта → `major`;
- новая функциональность/возможность → `minor`;
- фикс, рефакторинг, документация, инфраструктура, тесты → `patch`;
- каждая задача по улучшению завершается повышением версии минимум на `patch`;
  версия никогда не уменьшается;
- повышение версии входит в тот же локальный коммит задачи.

Начальная точка — `1.0.0` (эта задача задаёт базовую версию, отдельного bump из
`0.1.0` нет).

### 6. Тесты

- Бэкенд, `tests/test_version.py`: `get_app_version()` совпадает с версией
  `pyproject.toml`; `get_git_sha()`/`get_build_date()` читают env, пустая
  строка → `None`.
- Бэкенд, `tests/test_api.py` (класс `TestVersion`): `GET /api/v1/version`
  возвращает `200` и ключи `version`/`git_sha`/`build_date`; версия совпадает с
  `pyproject.toml`; при заданных env значения прокидываются.
- Фронтенд, `AppVersion.test.ts`: мокирует `../api/version`; проверяет рендер
  `v1.2.3`, наличие sha/даты при их задании, отсутствие вывода при ошибке.
- Скрипты, `tests/test_bump_version.py`: `patch`/`minor`/`major` на временных
  копиях `pyproject.toml` и `package.json`; ошибка на неверном аргументе.
- `tests/test_update_script.py`: docker-заглушка фиксирует `GIT_SHA`/`BUILD_DATE`
  из окружения; проверяется, что они непустые и `GIT_SHA == git rev-parse HEAD`.

### 7. Документация и спеки (отдельным шагом после кода)

- ADR `specs/decisions/0011-project-versioning.md` (контекст, решение,
  альтернативы, последствия).
- `specs/contracts/api-contract.md` — описать `GET /api/v1/version`.
- `specs/domains/web-ui.md` — футер показывает версию, sha и дату сборки.
- `specs/architecture/layers.md` — модуль `version.py`, env-переменные сборки.
- `specs/INDEX.md` — строка task→spec и директория (добавить `0011`).
  `0010` в `INDEX.md` уже есть.
- `specs/META.md` — добавить `0010` (сейчас отсутствует) и `0011` в список
  decisions.
- `AGENTS.md` — раздел «Версионирование»: источник истины, правило semver,
  `bump-version.sh` в конце задачи.
- `CONTEXT.md` — при необходимости короткий термин «Версия проекта».

## Затрагиваемые файлы

- `pyproject.toml` (версия `1.0.0`)
- `src/purl_resolver/version.py` (новый)
- `src/purl_resolver/routes/version.py` (новый)
- `src/purl_resolver/router.py` (регистрация роута)
- `Dockerfile`, `docker-compose.yml`, `scripts/update.sh` (build-args)
- `frontend/src/api/version.ts` (новый)
- `frontend/src/components/AppVersion.vue` (новый)
- `frontend/src/App.vue` (вставка компонента в футер)
- `frontend/src/i18n/locales/{en,ru}.json` (ключ `common.appVersion`)
- `frontend/package.json` (синхронизация версии скриптом)
- `scripts/bump-version.sh` (новый)
- `tests/test_version.py`, `tests/test_api.py`, `tests/test_bump_version.py`,
  `tests/test_update_script.py`
- `frontend/src/components/AppVersion.test.ts`
- `docs/superpowers/specs/2026-12-07-project-versioning-design.md` (этот документ)
- `specs/*` и `AGENTS.md`

## Что остаётся на усмотрение планировщика/билдера

- Точное форматирование даты в футере (`YYYY-MM-DD` vs полная дата) и содержимое
  `title`/tooltip.
- Передавать ли версию в `FastAPI(title=…, version=…)` для OpenAPI (необязательно,
  на отображение не влияет).
- Форма хранения состояния загрузки: компонент с `fetch` внутри или отдельный
  composable — компонент достаточен.
- Кеширование `get_app_version()` на процесс через `functools.lru_cache`.
