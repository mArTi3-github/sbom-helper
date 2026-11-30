# Устойчивое обновление sbom-helper: hardening `scripts/update.sh`

## Intent / Зачем

Обновление prod-стенда 2026-11-30 через `scripts/update.sh` завершилось
некорректно и потребовало ручного вмешательства. Логи лежат в
`.misc/addictional_materials/debug/2026-11-30-update-logs/sbom-helper-update-logs.txt`.

Цель — сделать штатное обновление самовосстанавливающимся: один сбой (права на
bind-mount, прерванный checkout, неудачная сборка) не должен оставлять git-дерево
в рассогласованном состоянии, а rollback не должен пересобирать образ из этого
дерева. Обновление, которое меняет сам `scripts/update.sh`, должно продолжаться
уже новой версией скрипта.

## Наблюдаемая цепочка отказа

1. **Права на `searxng/`.** `docker-compose.yml` монтирует `./searxng` в
   `/etc/searxng` с `rw`. Entrypoint образа `searxng/searxng` при старте от root
   выполняет `chown -R searxng:searxng` на смонтированный каталог (проверено на
   образе: uid/gid 977). После первого запуска `./searxng` на хосте принадлежит
   `977:977`, и deploy-пользователь не может туда писать.
2. **Неатомарный `git pull`.** Fast-forward checkout успел записать новые файлы
   (untracked) и часть изменённых tracked-файлов, затем упал на
   `searxng/limiter.toml` / `searxng/settings.yml`:
   `Permission denied`. `HEAD` остался на `ac47cbc`, дерево — смешанное.
3. **Авто-stash усугубил состояние.** Следующий запуск увидел изменённые
   tracked-файлы и сделал `git stash push`, убрав вторую половину обновления
   (например, новые типы в `frontend/src/types/api.ts`), но оставив untracked
   `Logs.vue` и `logs.ts`. Сборка фронтенда упала на `TS2305`.
4. **Rollback пересобрал сломанное дерево.** `cleanup()` выполняет
   `docker compose up -d`, а `pull_policy: build` в `docker-compose.yml`
   заставляет Compose собирать образ из текущего рабочего дерева. Сборка упала,
   rollback завершился сообщением `Rollback failed`.

`scripts/update.sh` в диапазоне `ac47cbc..b85a9a4` не менялся, поэтому вызов
новой версии скрипта не предотвратил бы именно этот инцидент. Это отдельная
страховка на будущее.

## Goals

- Обновление проходит на стенде, где `searxng/` уже стал `searxng:searxng`.
- После любого сбоя git-дерево остаётся согласованным либо восстанавливается
  автоматически при следующем запуске.
- Rollback возвращает предыдущий образ и не пересобирает его из рабочего дерева.
- Если обновление меняет `scripts/update.sh`, процесс продолжается новой версией.
- `.env`, `data/` и бэкапы не теряются.
- Понятные логи: что именно восстановлено, что засташено, что откатили.

## Non-goals

- Изменение поведения приложения, API или моделей данных.
- Перевод SearXNG на non-root пользователя.
- Замена Docker Compose или введение внешнего deploy-оркестратора.
- Пиннинг тега `searxng/searxng`.
- Автоматическое возвращение (`stash pop`) локальных tracked-изменений.
- Межконтейнерная унификация логов.

## Anti-goals

- `git clean -fd`: `.env` не отслеживается и не игнорируется, его удалит.
- `git reset --hard` без сохранения tracked-изменений в stash.
- Молчаливый `git stash pop || true`.
- Rollback, который собирает образ из рабочего дерева.
- Скрытие реальной ошибки за «успешным» rollback.

## Constraints

- Ubuntu, bash, Docker Compose v2+. `--no-build` проверен на Compose v5.8 и
  перекрывает `pull_policy: build`; флаг давний, но в тестах фиксируем именно
  вызов, а не поведение демона.
- Скрипт запускается непривилегированным deploy-пользователем. `sudo` не
  требуется: chown делается одноразовым контейнером через Docker.
- `.env` остаётся untracked; `.env.example` — tracked.
- Без новых зависимостей (`jq`, `yq` и т.п. не добавляем).
- Сохраняются интерфейс `./scripts/update.sh [-v] [branch]` и текущие сообщения
  об успехе.

## Approaches

- **A. Точечное закрытие всех четырёх причин (выбран).** `FORCE_OWNERSHIP=false`
  для SearXNG + аварийный chown в скрипте; детерминированное согласование
  git-состояния; rollback по предыдущему image id с `--no-build`; re-exec новой
  версии скрипта. Закрывает и текущий инцидент, и класс похожих.
- **B. Минимальное «не навреди».** Только chown, отказ от авто-stash при
  untracked-коллизиях и `--no-build` в rollback. Проще, но после прерванного
  pull восстановление остаётся ручным.
- **C. Разделить bootstrap и логику деплоя.** Стабильный `update.sh` забирает и
  запускает версионируемую логику. Чисто решает self-update, но добавляет
  движущихся частей и документации.

Выбран A: он закрывает причины инцидента и не вводит новой архитектуры деплоя.

## Design

### 1. `searxng/` больше не меняет владельца

В `docker-compose.yml` сервису `searxng` добавляется
`FORCE_OWNERSHIP=false`. Entrypoint при `id -u = 0` тогда не делает
`chown -R searxng:searxng` на bind-mount, а только печатает предупреждение;
файлы остаются принадлежащими deploy-пользователю и доступны контейнеру на
чтение. Контейнер по-прежнему запускается от root — это осознанно, чтобы не
ломать внутренние пути образа.

Для уже сломанных установок `update.sh` перед git-операциями проверяет, что
каталог `searxng/` доступен на запись текущему пользователю. Если нет —
выполняет:

```bash
docker run --rm -v "$SCRIPT_DIR/searxng:/target" \
  --entrypoint chown searxng/searxng:latest -R "$(id -u):$(id -g)" /target
```

Если chown не удался (Docker недоступен, образ отсутствует), скрипт
останавливается с понятным сообщением и не трогает git-дерево.

### 2. Git-обновление без полуприменённого состояния

Порядок:

1. `git fetch origin "$BRANCH"` — без изменения рабочего дерева; обновляет
   `origin/$BRANCH` и делает доступной ветку, которой ещё нет локально.
2. `git checkout "$BRANCH"` (если текущая ветка другая). Если переключение
   невозможно из-за локальных изменений — abort с сообщением, без авто-stash.
3. `OLD_HEAD="$(git rev-parse HEAD)"` — **после** переключения, чтобы базой был
   целевой бранч, а не покинутая ветка.
4. `TARGET="$(git rev-parse "origin/$BRANCH")"`.
5. Если `OLD_HEAD == TARGET` — обновление кода не требуется.
6. Если `OLD_HEAD` не является предком `TARGET` — abort: ветки разошлись, нужен
   ручной разбор. Автоматический merge не делаем.
7. Собираем:
   - `CHANGED` — пути, изменённые между `OLD_HEAD` и `TARGET`;
   - `UNTRACKED` — `git ls-files --others --exclude-standard`;
   - `DIRTY` — `git diff --name-only OLD_HEAD` (staged + unstaged tracked).
8. Если `UNTRACKED ∩ CHANGED` непусто — это признак прерванного предыдущего
   обновления. Перед reset, если `DIRTY` непусто, tracked-изменения сохраняются
   в stash (без авто-pop), чтобы не потерять возможные локальные правки. Затем
   выполняется `git reset --hard "$TARGET"`. Проверено: такой reset
   перезаписывает только untracked-файлы, чьи пути есть в целевом коммите, и
   оставляет `.env`, `data/` и прочие неконфликтующие untracked-файлы.
9. Иначе, если `DIRTY` непусто — `git stash push -m "auto-stash before deploy ..."`
   (только tracked), запоминаем ref и **не делаем `stash pop`**. В лог пишем,
   как восстановить изменения вручную. Это осознанно: авто-pop после обновления
   может вернуть несовместимые правки и снова сломать дерево.
10. Иначе — `git merge --ff-only "$TARGET"`.

После успешного обновления, если `scripts/update.sh` изменился между старым
`HEAD` и новым:

- проверяем `bash -n scripts/update.sh`;
- при успехе делаем `exec` новой версии с исходными аргументами и
  `SBOM_UPDATE_REEXEC=1`, затем выходим из текущего процесса;
- при ошибке синтаксиса — abort до сборки, чтобы не запускать заведомо сломанный
  деплой.

Повторный запуск идемпотентен: `HEAD == TARGET`, merge пропускается, деплой
продолжается.

### 3. Rollback без пересборки

Перед сборкой скрипт запоминает id текущего образа приложения (из контейнера
`sbom-helper`, иначе из `sbom-helper:latest`) и тегирует его
`sbom-helper:previous`.

Флаг `DEPLOY_STARTED` выставляется непосредственно перед `docker compose up`.
Trap при ненулевом exit code:

- если `DEPLOY_STARTED=false` — контейнеры не трогаем, только сообщаем, на каком
  этапе остановились (git, права, pull образов);
- если `DEPLOY_STARTED=true` и есть предыдущий образ — возвращаем тег
  `sbom-helper:latest` на сохранённый id и выполняем
  `docker compose up -d --no-build --remove-orphans --wait --wait-timeout 120`;
- если предыдущего образа нет или rollback упал — явное
  `Rollback failed — manual intervention required` с перечнем шагов.

`--no-build` обязателен: он перекрывает `pull_policy: build`, поэтому rollback
не зависит от содержимого рабочего дерева. Сам `pull_policy: build` сохраняем,
чтобы ручной `docker compose up -d` продолжал пересобирать образ, как задумано
коммитом `a72d480`.

### 4. Защита `.env`

В `.gitignore` добавляется `.env`. Это не требуется для текущего инцидента, но
убирает риск потерять секреты при будущих ручных `git clean`/reset-сценариях.
`.env.example` остаётся tracked.

### 5. Тесты

Добавляется `tests/test_update_script.py` (pytest). Тесты герметичны: временный
git-репозиторий с bare-remote, `PATH` с заглушками `docker` и `docker compose`,
без реального Docker. Сценарии:

- чистый fast-forward — merge, один вызов сборки, stash не создаётся;
- untracked-коллизии от прерванного обновления — `reset --hard` на target,
  `.env` сохранён, сборка продолжается;
- только tracked-изменения — stash создан, merge выполнен, stash не pop-нут;
- разошедшиеся ветки — abort до сборки;
- ошибка сборки — вызывается `docker tag <prev> sbom-helper:latest` и
  `up -d --no-build`, а не `--build`;
- новая версия `scripts/update.sh` в target — происходит re-exec, guard
  предотвращает цикл;
- `searxng/` не writable — chown-контейнер вызывается до git-операций.

Дополнительно: `bash -n scripts/update.sh`, `docker compose config`, полный
`pytest -q` (при недоступной внешней сети — `SKIP_E2E=1`).

### 6. Документация и спеки

- `README.md`, раздел обновления: поведение при прерванном обновлении, stash,
  rollback, `FORCE_OWNERSHIP`, self-update.
- `specs/architecture/layers.md` — `FORCE_OWNERSHIP=false` и поведение
  bind-mount `./searxng`.
- Новый ADR `specs/decisions/0010-update-script-hardening.md` с решением:
  reset при untracked-коллизиях, отказ от авто-pop, `--no-build` для rollback,
  re-exec новой версии скрипта.
- Обновления спеков выполняются после кода через `vibespec-update`.

## What's left to the builder

- Имена shell-функций и точные формулировки логов.
- Нужен ли `flock` от параллельных запусков (в текущем объёме не обязателен).
- Детали заглушек Docker в тестах и способ фиксации вызовов.
- Формулировки README/ADR.

## Verification

- `bash -n scripts/update.sh`
- `.venv/bin/python -m pytest -q tests/test_update_script.py`
- `.venv/bin/python -m pytest -q` (при необходимости `SKIP_E2E=1`)
- `docker compose config` без ошибок интерполяции
- Ручной прогон на временном клоне с искусственно испорченным `searxng/`
  (опционально, вне CI)
