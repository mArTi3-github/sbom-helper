# Единый формат логов sbom-helper и защита секретов

## Intent / Зачем

Prod-логи sbom-helper (набор `docker compose logs` от 2026-11-29) показали
три класса проблем.

1. **Утечка секретов.** Логгер `httpx` на уровне INFO печатает URL целиком, включая
   query-параметр `api_key`: `packages.ecosyste.ms/.../lookup?purl=...&api_key=...`
   и `libraries.io/api/GitHub/pip?api_key=...`. Это не единственный канал: строка
   `httpx.HTTPStatusError` тоже содержит полный URL с ключом, а она логируется как
   `...: %s, exc` в `resolver/ecosystems.py:102`, `resolver/librariesio.py:89`,
   `resolver/retry.py:66,78`. Дополнительно: `main.py:53` логирует строку подключения
   к БД с паролем, а `settings_store.py:76` может вывести `ValidationError`, в тексте
   которого Pydantic печатает входные значения (потенциально весь файл настроек с
   ключами).
2. **Формат.** Таймстемпов в логах sbom-helper нет вообще: `basicConfig(force=True)`
   (`main.py:65`, `routes/settings.py:79`) задаёт только уровень, а дефолтный формат
   даёт `LEVEL:name:message`. `uvicorn.access` вообще имеет собственные handler и
   формат, поэтому строки не единообразны.
3. **Шум и информативность.** 1154 из 2233 строк (~52%) — `GET /health` от
   Docker-healthcheck; ещё 141 — поллинг `/api/v1/jobs/<id>`; access-лог печатает
   каждый `/assets/*.js|css`. При этом полезных событий не хватает: нет лога
   завершения задачи (только создание), нет сводки batch-резолва, нет цепочки
   резолверов и флагов при старте. Поэлементные успехи на INFO дадут тысячи строк на
   больших SBOM.

Задача этой сессии — backend-часть: пункты 1 и 3. Раздел «Логи» в веб-интерфейсе
(пункт 2) выносится в отдельную сессию и на текущий формат не влияет, потому что
веб-раздел будет захватывать `LogRecord` в процессе, а не парсить stdout.

## Goals / Non-goals / Anti-goals

**Goals**
- Единая конфигурация логирования для root, `uvicorn`, `uvicorn.error`,
  `uvicorn.access` с одним форматом: UTC-таймстемп с миллисекундами, уровень,
  короткое имя логгера, опциональный `job=<id>`, сообщение.
- Гарантированная редакция секретов в итоговой строке, включая `record.args`,
  тексты исключений и трейсбеки, из любого логгера (`httpx`, `uvicorn`, сторонние).
- Убрать шум: `/health` и статика из access-лога; per-request INFO от `httpx`.
- Привести уровни в соответствие со смыслом: поэлементные успехи и ожидаемые
  неудачи проб — DEBUG, ошибки/retry/security-сигналы — WARNING.
- Добавить полезные события: старт и конфигурация, жизненный цикл job, сводка
  batch-резолва, изменение настроек.
- Сохранить возможность менять `log_level` из Settings UI без перезапуска.
- Гигиена логов `db` и `searxng`: UTC и меньше шума через их штатные настройки
  (формат строк остаётся их собственным).

**Non-goals**
- Раздел «Логи» в веб-интерфейсе, стриминг, фильтры и поиск (отдельная сессия).
- **Единый формат строк между контейнерами** (`db`, `searxng`) через log
  pipeline (Vector/Fluent Bit/Promtail). В этой сессии — только гигиена их
  конфигурации; реальная унификация форматов — отдельная сессия C перед сессией B,
  если в UI нужны логи нескольких сервисов.
- JSON-формат строк, запись логов в файл, ротация, внешние агрегаторы.
- Request-id / корреляция HTTP-запросов в каждой строке (логичнее вместе со
  стримингом в следующей сессии). `job_id` для пайплайна задач — входит.
- Изменение дефолтного уровня логирования и существующего контракта
  `GET/PATCH /api/v1/settings` (поле `log_level` уже есть).
- Логирование тел запросов/ответов.

**Anti-goals**
- Не подавлять ошибки: после правок WARNING/ERROR по-прежнему видны, редакция не
  скрывает сам факт ошибки — только значения секретов.
- Не ломать Docker-healthcheck: `/health` продолжает отвечать, просто не попадает в
  access-лог.
- Не «маскировать всё подряд»: commit SHA (40 hex), PURL и обычные URL должны
  оставаться читаемыми.
- Не терять диагностику: если раньше ошибка писалась в WARNING с текстом, после
  правки она остаётся в WARNING (меняется только формат/редакция).

## Constraints

- Python 3.11+, стиль проекта: `from __future__ import annotations`, строки ≤ 100
  (`ruff`), типизация.
- Уровень берётся из `AppSettings.log_level` (`settings_store.py:27,48`) и уже
  меняется на лету через `PATCH /api/v1/settings` (`routes/settings.py:124-156`).
- `main.py` в `lifespan` вызывается после того, как uvicorn сконфигурировал свои
  логгеры, поэтому переконфигурация uvicorn-логгеров из `lifespan` допустима.
- Приложение работает одним процессом uvicorn; handler пишет в stdout, `docker
  compose logs` объединяет stdout/stderr.
- Продакшн-логи содержат и другие сервисы (`searxng`, `db`). Формат их stdout
  задаётся их образами, поэтому в этой сессии мы **не** приводим их строки к формату
  sbom-helper: меняем только штатные настройки (UTC, префикс Postgres, шум
  SearXNG). Единый формат между контейнерами — сессия C.

## Approaches

Рассматривались три способа.

1. **Централизованная конфигурация + редакция в форматтере — выбрано.**
   Один модуль `logging_config.py` переконфигурирует root и uvicorn-логгеры, один
   `Formatter` с UTC-таймстемпом, редакция выполняется над уже готовой строкой
   (`Formatter.format`), поэтому ловит и `record.args`, и трейсбеки. Шум режется
   фильтром access-лога. Плюс: читаемо в `docker compose logs`, закрывает утечки
   независимо от источника, всё в одном месте. Минус: не JSON.
2. **JSON-строка на каждый лог.** Удобно для агрегаторов и будущего UI, но хуже
   читается в `docker compose logs`, а веб-раздел всё равно будет работать с
   `LogRecord`, а не с текстом. Для текущих целей выгоды не даёт.
3. **Точечный патч.** Заглушить `httpx`, замаскировать URL БД, отфильтровать
   `/health`. Дёшево, но не решает формат, корреляцию и утечки через тексты
   исключений — пункт 3 не закрывает.

## Как устроено (решённые решения)

### 1. Модуль `src/purl_resolver/logging_config.py`

Публичные функции:

- `configure_logging(level: int | str) -> None` — идемпотентная настройка:
  - создаёт `logging.StreamHandler(sys.stdout)`;
  - ставит на handler `ContextFilter` (добавляет `job_part`) и `NoiseFilter`
    (режет шум access-лога);
  - ставит `RedactingFormatter`;
  - на root заменяет только собственный handler (помеченный атрибутом), не трогая
    сторонние handlers (например, pytest `caplog`); уровень root = `level`;
  - для `uvicorn`, `uvicorn.error`, `uvicorn.access`: очищает `handlers`,
    `propagate = True`, уровень = `level`, чтобы все строки шли через общий handler;
  - `httpx` и `httpcore` — уровень `WARNING`;
  - `asyncio` — не ниже `WARNING` (защита от DEBUG-шума).
- `redact_text(text: str) -> str` — редакция секретов в произвольной строке.
- `redact_url(url: str | None) -> str | None` — удаляет userinfo из URL
  (переносит существующий `_redact_url` из `source_archive/service.py:288` в общий
  модуль; `source_archive` импортирует его оттуда).
- `RedactingFilter(logging.Filter)` — редактирует сам `LogRecord` до вывода:
  `record.msg` и строковые элементы `record.args` (tuple/list/dict/VALUES) через
  `redact_text`; при наличии `exc_info` и отсутствии `exc_text` заранее рендерит
  трейсбек и кладёт редактированный текст в `record.exc_text`. Это делает запись
  безопасной для любого handler'а, который добавит фильтр; тот же фильтр будет
  переиспользован разделом «Логи» в следующей сессии.
- `RedactingFormatter(logging.Formatter)` — `format()` вызывает `super().format()`
  и дополнительно прогоняет результат через `redact_text` (страховка для строк,
  собранных из `msg`/`args`/`exc_text`). `formatTime()` отдаёт
  `datetime.fromtimestamp(record.created, tz=timezone.utc)` в ISO-8601 с
  миллисекундами и `Z`.
- `job_id` передаётся через `contextvars.ContextVar` (`set_job_id`/`reset`), а не
  через `LoggerAdapter`: так `[job=<id>]` получают все записи, включая резолверы,
  валидацию и source-archive, которые пишут обычные модульные логгеры. `ContextVar`
  task-local, поэтому параллельные HTTP-запросы и другие задачи не наследуют чужой
  `job_id`. `ContextFilter` читает значение из `ContextVar` (или из
  `record.job_id`, если задано явно) и выставляет
  `job_part = f" [job={job_id}]"`, иначе `""`.
- `NoiseFilter` — для записей `uvicorn.access` возвращает `False`, если метод GET и
  путь (без query) равен `/health`, начинается с `/assets/`, начинается с `/logo_`
  или равен `/favicon.ico`; остальное пропускает.

Формат строки:

```
%(asctime)s  %(levelname)-8s  %(name)s%(job_part)s  %(message)s
```

Имя логгера сокращается: префикс `purl_resolver.` отбрасывается (`ContextFilter`),
`uvicorn.*` остаётся как есть. Пример:

```
2026-11-29T13:10:42.123Z  INFO      resolver.ecosystems  ecosyste.ms resolved pkg:deb/...
2026-11-29T13:10:42.456Z  WARNING   service              URL ... is invalid, skipping
2026-11-29T13:10:43.001Z  INFO      job_manager  [job=8c7...]  Job 8c7... completed in 12.4s
```

Вызовы:
- в `main.py` **на уровне модуля** (после импортов, до `lifespan`) —
  bootstrap-вызов `configure_logging(logging.INFO)`. Uvicorn конфигурирует свои
  логгеры в `Config.__init__`, а импорт приложения (`config.load()`) происходит
  позже в `Server._serve`, но до строк `Started server process` и
  `Waiting for application startup.`. Поэтому bootstrap успевает перевести и эти
  две ранние строки в общий формат. Настройки на этом шаге не читаются, файлы не
  пишутся;
- в начале `lifespan`: `SettingsStore`, `configure_logging(log_level)` до
  подключения к БД, чтобы стартовые строки приложения уже были в едином формате;
  убрать `logging.basicConfig(force=True)` на `main.py:65`;
- в `routes/settings.py`, `_reconfigure_logging()` заменить `basicConfig` на
  `configure_logging(app_settings.log_level_as_int())`.

### 2. Редакция секретов

Редакция работает на двух уровнях: `RedactingFilter` чистит сам `LogRecord`
(`msg`, строковые `args`, `exc_text`) для любого handler'а, к которому его
подключат, а `RedactingFormatter` дополнительно чистит итоговую строку как
страховку. `redact_text` применяет к строке (case-insensitive) набор регулярных
выражений:

- query/form-параметры и key-value:
  `(api[_-]?key|access[_-]?token|token|secret|password|passwd|pwd|authorization)`
  со значением до `&`, пробела, кавычки, запятой или `;` → значение `***`;
- `Authorization: Bearer <...>` → `Bearer ***`;
- JSON-поля: `"api_key"|"token"|"secret"|"password"|"authorization": "..."` →
  `"***"`;
- userinfo в URL: `scheme://user:password@host` → `scheme://host` (через
  `redact_url`-логику; в тексте — регуляркой).

Отдельно:
- `main.py:53` логирует `redact_url(storage_settings.url)` вместо сырого URL;
- `settings_store.py:76` — убрать текст исключения из сообщения, оставить
  `logger.warning("Corrupt settings file at %s, using defaults", self._path)`
  (без `exc_info`), чтобы `ValidationError` с `input_value` не утёк.

Осознанное ограничение: не маскируем «длинные hex/base64» эвристикой, потому что
`commit_sha` — тоже 40 hex и он полезен в логах. Редакция привязана к именам
секретных полей и к userinfo URL.

### 3. Подавление шума

- `NoiseFilter` убирает из access-лога `/health` и статику (см. выше).
- `httpx`/`httpcore` — `WARNING`: per-request строки `HTTP Request: GET ...` больше
  не пишутся. Исходы запросов по-прежнему видны из логов резолверов.
- Поллинг `GET /api/v1/jobs/<id>` **остаётся** в access-логе на INFO (реальная
  активность, небольшой объём).
- `uvicorn.error`/`uvicorn` стартовые строки остаются, но в общем формате.

### 4. Уровни и новые события

**Понижение до DEBUG (поэлементные успехи и ожидаемые неудачи):**

- `resolver/ecosystems.py:93` — `ecosyste.ms resolved ...` (ошибки на `:95,99,102`
  остаются WARNING);
- `resolver/librariesio.py:77` — `libraries.io resolved ...` (ошибки остаются);
- `resolver/depsdev.py:169` — `deps.dev resolved ...`;
- `resolver/llm.py:214` — `llm resolving ... (attempt ...)`, `:234` —
  `llm resolved ...`; warnings остаются WARNING;
- `resolver/purl2repo.py:56` — `does not support type ..., skipping`;
- `service.py:110` — `Resolution cache hit`, `:166` — `Stored result`;
- `validation_service.py:27,30` — `Validation cache hit/miss`;
- `sbom_enrichment.py:114,127` — `Removed VCS ref ...`;
- `url_validator.py`: «failed/timed out/uncertain» пробы git/svn/hg/fossil
  (`:274,282,290,297,313,321,332,348,356,367,408,435,474,477`) → DEBUG. **Остаются
  WARNING:** private IP (`:61`), отказ/редирект на private (`:381,398,415,422`),
  ошибка connectivity probe (`:94`), subreaper (`:171`), неожиданное исключение
  (`:506`), «confirmed ... as repository» (`:285,324,359,402,431`) → DEBUG.

**Новые INFO-события:**

- Старт (`main.py`): санитизированный адрес БД (host/db без пароля), цепочка
  резолверов по именам (`", ".join(r.name ...)`), ключевые флаги (ecosystems,
  librariesio, depsdev, apk, llm) и уровень лога.
- Жизненный цикл job (`job_manager.py`). В начале `_process_job` выставляется
  `set_job_id(job_id)` (сброс в `finally`), поэтому `[job=<id>]` автоматически
  появляется и у логов `SbomEnrichmentPipeline`, `PurlResolutionService`,
  резолверов и валидации, вызванных внутри задачи:
  - `Job <id> started (file=...)` после перевода в `running` (без счётчика
    компонентов: на этом этапе SBOM ещё не распарсен);
  - в `SbomEnrichmentPipeline.process` после `collect_components` —
    `Collected <n> components (<m> need enrichment)`; после дедупликации —
    `Resolving <k> unique PURLs` (`sbom_enrichment.py:151,186-205`);
  - `Job <id> completed in <.>s: found=<n> not_found=<n> skipped=<n> removed=<n>`
    из `result.report["summary"]` (`sbom/reporter.py:94-104`);
  - `Job <id> failed after <.>s: <reason>` при `SbomParseError`/`Exception`.
  - Сохранить существующие `Created job`, `Re-enqueued`, `cleaned up`.
- Batch-резолв (`routes/resolve.py`): после `resolve_many` —
  `Batch resolve: requested=<n> resolved=<n> unresolved=<n> errors=<n> archive=<bool> duration=<.>s`,
  плюс разбивка `resolved` по `response.resolver` (например,
  `by_resolver={purl2repo: 5, deps.dev: 2}`).
- Изменение настроек (`routes/settings.py`): `Settings updated: <comma-separated keys>`
  — только имена ключей из `update_data`, без значений; при смене `log_level`
  добавить новый уровень в сообщение.
- Логи ошибок, где не хватает контекста, дополнить `purl`/`resolver`/`job_id`, не
  меняя уровень.

### 5. Динамическое изменение уровня

`_reconfigure_logging()` вызывает `configure_logging(level)` вместо
`basicConfig(force=True)`. Функция идемпотентна: повторный вызов не плодит handlers
и фильтры (собственный handler пересоздаётся, uvicorn handlers заменяются,
сторонние root-handlers сохраняются). Смена `log_level` из Settings UI применяется
без перезапуска.

### 6. Гигиена `db` и `searxng` (формат остаётся их собственным)

Цель — единая таймзона и меньше шума, а не приведение строк к формату
sbom-helper. Все изменения — штатная конфигурация образов.

**Postgres (`docker-compose.yml`, сервис `db`).** Добавить `command`:

```yaml
command:
  - postgres
  - -c
  - log_timezone=UTC
  - -c
  - "log_line_prefix=%m [%p] %q%u@%d "
  - -c
  - log_min_messages=warning
```

`%m` даёт timestamp с миллисекундами, `%p` — pid, `%u@%d` — user@db; время
совпадает с приложением (UTC). `log_min_messages=warning` фиксирует уровень
явно; `log_statement` не трогаем (по умолчанию `none`).

**SearXNG (`searxng/settings.yml`, `searxng/limiter.toml`).**

- `general.contact_url` — устраняет ошибки регистрации `wikipedia`,
  `wikidata`, `openstreetmap` (`... requires general.contact_url`).
- `engines` с `disabled: true` для `ahmia` и `torch` — эти движки в текущем
  образе не регистрируются (`can't register engine`).
- Добавить `searxng/limiter.toml` (дефолтный шаблон SearXNG) — убирает
  `missing config file: /etc/searxng/limiter.toml`.
- Повторяющиеся CAPTCHA-варнинги `duckduckgo`: если после правок остаются,
  отключить движок `duckduckgo` (поиск продолжится через остальные движки) или
  оставить — решение строителя.
- `X-Forwarded-For nor X-Real-IP header is set!` относится к botdetection и
  зависит от отсутствия прокси-заголовков; если не устраняется настройкой,
  оставляем как есть.

Формат строк SearXNG не меняется — это ограничение образа; настоящая
унификация форматов между контейнерами вынесена в сессию C.

## Тесты

Новый `tests/test_logging_config.py`:

- `redact_text`: URL ecosyste.ms и libraries.io с `api_key`; строка
  `httpx.HTTPStatusError` с URL; `postgresql://user:pw@host/db`;
  `Authorization: Bearer ...`; JSON `{"api_key": "..."}`. Негативные: PURL
  `pkg:deb/debian/coreutils` и 40-hex commit SHA не меняются.
- `redact_url`: URL с userinfo → без userinfo; URL без userinfo не меняется;
  невалидный URL → `<invalid-url>`.
- `NoiseFilter`: `/health`, `/assets/x.js`, `/logo_64x64.png`, `/favicon.ico`
  отбрасываются; `/api/v1/jobs/<id>` и `/api/v1/resolve/batch` проходят.
- `configure_logging`: root и uvicorn-логгеры используют общий handler; уровень
  применяется; `httpx` = WARNING; повторный вызов не дублирует handlers.
- `RedactingFilter`: после фильтра `record.msg`, строковые `record.args` и
  `record.exc_text` не содержат секретов (проверяется на записи, перехваченной
  отдельным in-process handler'ом, — это модель будущего раздела «Логи»).
- `RedactingFormatter`: строка содержит UTC-таймстемп с `Z` и миллисекундами;
  `job_id` из `ContextVar` даёт `[job=...]`; секрет в `record.args` маскируется.
- `job_id`-контекст: запись внутри `set_job_id(...)` получает `[job=...]`, а
  параллельная задача без контекста — нет (проверка изоляции `ContextVar`).

Проверить, что существующие `PATCH /api/v1/settings` тесты (`tests/test_api.py`)
проходят с новой `_reconfigure_logging`, и что `tests/test_retry_helper.py` /
`tests/test_ecosystems_resolver.py` / `tests/test_librariesio_resolver.py` не
полагаются на INFO-уровень пониженных сообщений.

Конфигурация `db`/`searxng` unit-тестами не покрывается: проверка —
`docker compose config` без ошибок и ручной прогон `docker compose up` +
`docker compose logs` (UTC и префикс Postgres, отсутствие ошибок регистрации
движков / `contact_url` / `limiter.toml` у SearXNG).

## Документация и спецификации (отдельный шаг после кода)

- `README.md`, раздел «Viewing logs»: формат строки, редактирование секретов,
  подавление `/health`, смена `log_level` через Settings UI; отметить, что логи
  `db`/`searxng` остаются в своём формате (UTC + тише), а их унификация — через
  отдельный log pipeline (сессия C).
- `specs/` (через `vibespec-update`): зафиксировать политику логирования и
  редакции секретов; при необходимости добавить раздел в
  `specs/architecture/layers.md` и ссылку в `specs/INDEX.md`.

## Что остаётся строителю

- Точные регулярные выражения редакции (список секретных имён — ориентир) и
  порядок их применения.
- Точная ширина колонок и разделители в формате; сокращать ли ещё имена логгеров.
- Набор флагов, который печатается при старте.
- Формулировки новых сообщений (важны поля `purl`/`job`/`resolver`/counts/duration,
  а не точный текст).
- Нужно ли логировать сводку batch-резолва для SBOM-пайплайна отдельно, или
  достаточно `job completed`.

## Definition of Done

- `SKIP_E2E=1 .venv/bin/python -m pytest -q` зелёный; `ruff check` без новых
  замечаний.
- В `docker compose logs` строки sbom-helper имеют единый формат с UTC-таймстемпом
  и миллисекундами, включая ранние `Started server process` и
  `Waiting for application startup.` (bootstrap на уровне модуля); `/health` и
  `/assets/*` отсутствуют; нет строк `INFO:httpx:HTTP Request: ...`.
- Запись, перехваченная in-process handler'ом (модель будущего раздела «Логи»),
  уже не содержит секретов благодаря `RedactingFilter`.
- `grep` по логам не находит значений `api_key` для ecosyste.ms/libraries.io,
  пароля БД и тел `Authorization`.
- Смена `log_level` в Settings UI меняет детализацию без перезапуска.
- Появляются строки о старте с цепочкой резолверов, о старте/завершении/провале
  job и сводка batch-резолва.
- `docker compose config` валиден; логи Postgres идут в UTC с информативным
  префиксом; у SearXNG исчезли ошибки регистрации движков, `contact_url` и
  `missing limiter.toml`. Формат строк `db`/`searxng` при этом остаётся их
  собственным — межконтейнерная унификация не входит в эту сессию.
- Существующее поведение API и резолва не изменилось.
