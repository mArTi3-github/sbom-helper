# Удаление dev-контура: единая конфигурация разворачивания

## Intent / Зачем

В проекте исторически есть два способа запуска: dev (стадия `dev` в
`Dockerfile` + `docker-compose.override.yml` с hot-reload и монтированием
`./src`) и prod (`docker-compose.yml` с `target: prod`, используется
`scripts/update.sh`). Развитием занимается только ИИ-агент, человек dev-контур
вручную не использует.

Анализ 1144 сессий проекта (154 верхнеуровневых) показал, что агент запускал
приложение через dev-контур в 5 верхнеуровневых сессиях, последний раз —
2026-08-23. Основной цикл проверки — `.venv/bin/python -m pytest` и
`npm --prefix frontend run test/build`; `pytest` внутри контейнера не
запускался ни разу. Dev-специфичные возможности (`--reload`, монтирование
`./src`, `[dev]`-зависимости в образе) на практике не используются.

Разделение уже привело к расхождению: `docker-compose.override.yml` удалён из
git 2026-07-13 (`c1d85f0`) и добавлен в `.gitignore`, но локально остался и
делает текущий контейнер dev-контейнером. При этом README и
`specs/architecture/layers.md` продолжают описывать dev-контур как штатный.
В чистом клоне dev-контура фактически нет: остаётся только неиспользуемая
стадия `dev` в `Dockerfile`.

Цель — оставить единственную конфигурацию разворачивания: один prod-образ, один
способ запуска, без dev-стадии, override и `BUILD_TARGET`.

## Goals

- `docker compose up -d --build` собирает и запускает единственный runtime-образ.
- В `Dockerfile` остаются только `frontend-build` и одна runtime-стадия;
  стадия `dev` удалена.
- Нет `docker-compose.override.yml`, `BUILD_TARGET`, `target: dev`, `--reload`,
  editable-install и `[dev]`-зависимостей в образе.
- README и актуальные specs описывают одно поведение и не обещают hot-reload.
- После пересоздания контейнера приложение работает, healthcheck зелёный,
  данные в `./data` и volume `pgdata` сохраняются.
- Проверки `.venv`/`npm` не затронуты и проходят.

## Non-goals

- Удаление extra `[dev]` из `pyproject.toml`: он нужен для хостового `.venv`
  и тестов, к контуру разворачивания не относится.
- Изменение кода приложения, API, моделей данных или настроек.
- Переписывание исторических документов (`docs/superpowers/plans/`,
  `docs/superpowers/specs/` прошлых дат, `.misc/[old]/`) — они фиксируют
  состояние на момент написания.
- Изменение `scripts/update.sh`: он уже использует
  `docker compose -f docker-compose.yml` и prod-стадию.
- Добавление альтернативного hot-reload, compose-профиля или переменной
  `UVICORN_RELOAD`.
- Изменение управляемого worktree `.kilo/worktrees/scientific-fruit`.

## Anti-goals

- Оставить мёртвую стадию `dev` или строку `docker-compose.override.yml`
  в `.gitignore` — это позволит dev-контуру вернуться незаметно.
- Сохранить два пути запуска под разными именами.
- Потерять данные при пересоздании контейнера.

## Текущее состояние

- `Dockerfile:9-37` — стадия `dev`: editable-install, `.[dev]`, `--reload`.
  `Dockerfile:40-71` — стадия `prod`, используется по умолчанию.
- `docker-compose.yml:8` — `target: ${BUILD_TARGET:-prod}`; без override
  собирается prod-стадия.
- `docker-compose.override.yml` — не отслеживается git
  (`git ls-files` пуст), игнорируется `.gitignore:13`; локально содержит
  `target: dev`, монтирование `./src` и `./frontend/dist`, `UVICORN_RELOAD=true`.
- `README.md:287-302` — раздел «Dev Stand Deployment» с hot-reload.
- `specs/architecture/layers.md:540-553` — описание dev-стадии, override и
  frontend hot-reload.
- Текущий контейнер `sbom-helper` запущен в dev-режиме: в `Cmd` есть
  `--reload`, смонтированы `./src` и `./frontend/dist`.

## Подходы

### A. Полное удаление (выбран)

Удалить локальный override и строку из `.gitignore`, убрать стадию `dev`,
убрать `target`/`BUILD_TARGET`, обновить README и specs. Один образ, один
сценарий запуска.

Плюсы: нет дрейфа между конфигурациями, нет мёртвого кода и документации,
не остаётся лазейки для возврата dev. Минус: изменения кода требуют
пересборки образа, hot-reload отсутствует; для ИИ-агента это не важно.

### B. Удалить только override, стадию `dev` оставить

Минимум правок, но в `Dockerfile` остаётся неиспользуемая стадия, которую
придётся объяснять в документации. Задача решается наполовину, второй режим
может вернуться.

### C. Единый образ с опциональным hot-reload

Одна стадия, `UVICORN_RELOAD` по env и опциональное монтирование `./src`
через compose-профиль. Сохраняет быстрый цикл, но снова вводит второй режим
и потенциальный dev/prod drift. Потребности в нём нет.

Выбран A.

## Решения

1. Удалить локальный `docker-compose.override.yml` и строку
   `docker-compose.override.yml` из `.gitignore`.
2. В `Dockerfile` удалить стадию `dev` (строки 9-37). Оставить
   `frontend-build` и финальную стадию `prod`; имя `prod` сохранить.
   Содержимое prod-стадии не менять.
3. В `docker-compose.yml` удалить `build.target: ${BUILD_TARGET:-prod}`.
   Compose собирает последнюю стадию `Dockerfile` (prod). Остальной файл
   не менять.
4. В README удалить раздел «Dev Stand Deployment» и заменить его коротким
   разделом о пересборке после изменений кода: `docker compose up -d --build`
   (фронтенд собирается внутри образа). Quick Start не менять: `docker compose
   up -d` теперь сразу собирает prod-образ.
5. В `specs/architecture/layers.md` обновить раздел Container Deployment:
   две стадии (`frontend-build`, `prod`), один compose-файл, без override,
   `BUILD_TARGET` и frontend hot-reload.
6. `pyproject.toml`, `scripts/`, код приложения, тесты и исторические
   документы не менять.
7. Проверка: `docker compose config` без `target`; `docker compose build app`;
   `docker compose up -d --build`; healthcheck; `docker inspect` без
   `--reload` и без монтирования `./src`; `.venv/bin/python -m pytest -q`;
   `npm --prefix frontend run test`; `npm --prefix frontend run build`.
8. Операционное применение: после правок удалить локальный override,
   выполнить `docker compose down` и `docker compose up -d --build` (или
   `./scripts/update.sh`). Данные в `./data` и volume `pgdata` сохраняются.

## Риски и митигации

- **Нет hot-reload для ручной проверки UI.** Приемлемо: человек dev не
  использует, агент проверяет тестами; для просмотра UI — пересборка образа.
- **Устаревшие README/specs.** Обновляются в том же изменении; проверка
  поиском по `AS dev`, `BUILD_TARGET`, `docker-compose.override`, `--reload`.
- **Локальный override вернёт dev.** Файл удаляется, строка из `.gitignore`
  убирается; без стадии `dev` сборка с `target: dev` упадёт явно.
- **Неудачная сборка prod.** Prod-стадия уже используется `update.sh`;
  сборка проверяется до пересоздания контейнера.
- **Незакоммиченные посторонние изменения.** В worktree уже есть изменения
  `AGENTS.md`, `pyproject.toml`, `tests/...`; коммитить только файлы этой
  задачи.

## Критерии приёмки

- `docker-compose.override.yml` отсутствует на диске; в `.gitignore` нет
  строки про него.
- В `Dockerfile` нет `AS dev`, `.[dev]`, `--reload`.
- В `docker-compose.yml` нет `BUILD_TARGET` и `target`.
- README и `specs/architecture/layers.md` не упоминают dev-контур как штатный.
- `docker compose build app` и `docker compose up -d --build` успешны,
  контейнер healthy, `Cmd` без `--reload`, `./src` не смонтирован.
- `.venv/bin/python -m pytest -q` проходит.
- `npm --prefix frontend run test` и `npm --prefix frontend run build` проходят.

## Что остаётся исполнителю

Точные правки файлов, порядок проверок и коммиты определяются планом
(`writing-plans`). Исторические документы и worktree не трогать.
