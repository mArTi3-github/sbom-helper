# Раздел «Логи» в веб-интерфейсе sbom-helper

## Intent / Зачем

Сессия A привела логи приложения к единому формату и закрыла утечки секретов,
но смотреть их по-прежнему можно только через `docker compose logs`. Для
диагностики в браузере нужен раздел «Логи»: живой поток текущего запуска,
фильтры по уровню, логгеру и `job_id`, полнотекстовый поиск, пауза, автоскролл,
очистка, копирование и понятное поведение при переподключении.

Источник — in-process `LogRecord`, а не парсинг stdout. Это позволяет сохранить
структуру записи (уровень, логгер, `job_id`, `exc_text`) и переиспользовать
`RedactingFilter` сессии A.

## Goals / Non-goals / Anti-goals

**Goals**

- Новый маршрут `/logs`, пункт навигации «Логи» / "Logs" и плитка на главной.
- Живой поток логов текущего процесса через SSE.
- Просмотр: UTC-время с миллисекундами, уровень, короткое имя логгера,
  `job_id`, сообщение, раскрываемый `exc_text`.
- Фильтры по минимальному уровню, логгеру, `job_id`; полнотекстовый поиск.
- Пауза/возобновление без разрыва потока, автоскролл с отключением при ручной
  прокрутке, очистка вида, копирование видимых строк.
- Переключатель UTC/локальное время; по умолчанию UTC, как в stdout.
- Понятные состояния: подключение, live, переподключение, пауза, потеря части
  истории, ошибка подключения.
- Захваченные записи уже очищены `RedactingFilter`; тест это фиксирует.
- Обновить API-контракт, спеки, i18n (ru/en) и тесты.

**Non-goals**

- История, переживающая рестарт; файл, ротация, retention, чтение `docker
  compose logs`. Рестарт — новая пустая сессия.
- Логи `db` и `searxng` в UI. Их формат остаётся собственным; для межконтейнерной
  унификации нужна сессия C, и только после неё логи этих сервисов могут попасть
  в UI.
- WebSocket, авторизация, request-id/корреляция HTTP-запросов, JSON-формат
  stdout, выгрузка логов в файл.
- Изменение существующего контракта `GET/PATCH /api/v1/settings` и набора
  настроек.

**Anti-goals**

- Не логировать сам endpoint логов и не создавать рекурсию/шторм.
- Не показывать секреты даже при `DEBUG`; редакция обязательна до сохранения
  записи в буфер.
- Не терять ошибки: редакция скрывает значения, но не сам факт `WARNING`/`ERROR`.
- Не дублировать записи при переподключении и не выдавать разрыв истории за
  непрерывный поток.
- Не притворяться, что один процесс видит логи всех worker'ов.

## Constraints

- Python 3.11+, `from __future__ import annotations`, строки ≤ 100 (`ruff`),
  типизация. Frontend — Vue 3 + TypeScript + Vue Router + vue-i18n, тесты
  Vitest + `@vue/test-utils` + happy-dom.
- Приложение работает одним процессом uvicorn. Каждый процесс имел бы свой
  буфер; при multi-worker SSE-поток показывает только тот процесс, который
  принял соединение. Это фиксируется в контракте и спеке, а не маскируется.
- Захват идёт на уровне `logging.Handler`; `RedactingFilter` подключается к
  capture-handler'у до сохранения/отправки записи.
- `record.exc_info` остаётся на записи после редакции. В буфер и UI попадает
  только `record.exc_text` (или сообщение), никогда не сырой exception-объект.
- `configure_logging()` вызывается повторно при смене `log_level`; capture-handler
  должен переживать эту переконфигурацию и не дублироваться.
- Поток может писаться из потоков (`asyncio.to_thread` в резолверах и
  валидации); буфер и публикация подписчикам должны быть потокобезопасны.
- Проверки: `SKIP_E2E=1 .venv/bin/python -m pytest -q`, `ruff check`,
  `npm --prefix frontend run test`, `npm --prefix frontend run build`.
- Push и merge — только по явной просьбе; коммиты локальные, по задачам.

## Approaches

Рассматривались три варианта источника истории.

1. **Только живой ring buffer в памяти — выбран.** `deque(maxlen=2000)` в
   процессе, монотонный `seq`, replay из буфера по `Last-Event-ID`. Рестарт
   очищает историю, и UI это явно показывает. Не нужны writer, ротация,
   retention и парсинг; не пересекается с сессией C; диагностика после рестарта
   остаётся в `docker compose logs`.
2. **Живой поток + история в файле.** Переживает рестарт, но добавляет запись,
   ротацию, лимиты диска, чтение и второй источник истины. По объёму это почти
   отдельная задача и дублирует будущий log pipeline (сессия C).
3. **Живой буфер + опциональная файловая история настройкой.** Гибко, но
   появляются два режима, рост контракта настроек и вопросы миграции/очистки.
   Для текущей цели избыточно.

Выбран вариант 1.

## Как устроено

### Backend: захват записей

Новый модуль `src/purl_resolver/log_buffer.py`:

- `LogEntry` — dataclass: `seq`, `timestamp`, `level`, `levelno` (внутренний, не
  сериализуется), `logger`, `job_id`, `message`, `exc_text`, `pid`.
- `LogBuffer(maxlen=2000)`:
  - `deque(maxlen=2000)` и монотонный счётчик `seq` под `threading.Lock`;
    `seq` начинается с 1 и непрерывен в пределах процесса;
  - `session_id` — случайный hex-идентификатор, создаётся вместе с буфером;
  - `append(record)` строит `LogEntry` и будит подписчиков;
  - `history(limit, level, logger, job_id, q)` возвращает отфильтрованный хвост;
  - `subscribe(after, initial)` создаёт `asyncio.Queue(maxsize=500)`,
    атомарно снимает backlog и регистрирует подписчика;
  - `unsubscribe(subscription)`;
  - `snapshot_meta()` — `session_id`, `pid`, `started_at`, `buffer_size`,
    `oldest_seq`, `latest_seq` (`oldest_seq`/`latest_seq` равны `null`, когда
    буфер пуст).
- `LogCaptureFilter(logging.Filter)` отбрасывает записи:
  - логгера `purl_resolver.routes.logs` и `purl_resolver.log_buffer`;
  - `uvicorn.access` для пути с префиксом `/api/v1/logs`.
- `LogCaptureHandler(logging.Handler)` при `emit`:
  - читает `record.getMessage()` (после `RedactingFilter` `args` уже пусты, а
    сообщение отредактировано) и `record.exc_text`;
  - определяет `job_id` из `record.job_id` или `current_job_id()`;
  - имя логгера сокращает, отбрасывая префикс `purl_resolver.`;
  - время берёт из `record.created` в UTC ISO-8601 с миллисекундами и `Z`;
  - кладёт `LogEntry` в `LogBuffer`.
- `install_capture_handler(buffer)` / `remove_capture_handler(handler)`:
  - идемпотентно удаляет предыдущий handler с маркером `_sbom_log_capture`;
  - создаёт handler с уровнем `DEBUG`;
  - добавляет фильтры в порядке `NoiseFilter`, `LogCaptureFilter`,
    `RedactingFilter`;
  - вставляет handler в `root.handlers` в позицию `0`, то есть **раньше**
    stdout-handler'а, и возвращает его.

Порядок важен: capture-handler должен видеть сырые `record.args` access-лога,
пока `RedactingFilter` их не свернул. При этом его собственный `RedactingFilter`
мутирует запись до stdout-handler'а. Поэтому `NoiseFilter` в
`logging_config.py` дополняется разбором уже отрендеренной строки: helper
`access_request_target(record)` сначала пробует `record.args`, затем ищет
`"<METHOD> <PATH> HTTP/..." <STATUS>` в `record.msg`. Это сохраняет подавление
`/health` и статики в stdout и позволяет `LogCaptureFilter` работать независимо
от порядка handler'ов. Оба случая покрываются тестами.

В `main.py`:

- в начале `lifespan`: `app.state.log_buffer = LogBuffer()`;
  `app.state.log_capture_handler = install_capture_handler(app.state.log_buffer)`;
- в `finally`: `remove_capture_handler(app.state.log_capture_handler)`.
- Записи до установки capture-handler'а (импорт модуля, самые ранние шаги
  `lifespan`) в UI не попадают; это осознанно и документируется.

`configure_logging()` не трогает capture-handler: он удаляет и пересоздаёт
только собственный stdout-handler. Capture остаётся на позиции `0` и при смене
`log_level` продолжает получать записи, которые проходит root-уровень.

### Backend: буфер, вытеснение, backpressure

- Буфер: 2000 записей, вытеснение самых старых (`deque(maxlen)`), `seq`
  продолжает расти.
- Начальная выдача: последние 200 записей; `initial=0` отключает backlog.
- Очередь подписчика: 500 событий. При переполнении удаляется самое старое
  событие очереди, счётчик `dropped` увеличивается; SSE-генератор отдаёт
  `event: dropped` с числом потерянных событий. Память подписчика ограничена.
- Heartbeat: комментарий `: keep-alive` каждые 15 секунд.
- Публикация из любых потоков: `loop.call_soon_threadsafe(...)`; очередь
  пополняется только в loop-потоке. Подписка и снятие backlog выполняются под
  тем же lock, что и `append`, поэтому записи не теряются и не дублируются;
  каждая подписка хранит `last_seq` и пропускает уже отданные записи.

### Backend: API

`GET /api/v1/logs/history`

- Query: `limit` (1–2000, default 200), `level` (DEBUG/INFO/WARNING/ERROR/
  CRITICAL — минимальный уровень), `logger` (подстрока, case-insensitive),
  `job_id` (подстрока, case-insensitive), `q` (подстрока по `message` и
  `exc_text`, case-insensitive).
- Response 200: `{entries, oldest_seq, latest_seq, buffer_size, pid, started_at}`;
  `entries` — в хронологическом порядке.
- Невалидные query-параметры → 422 (стандартная валидация FastAPI).

`GET /api/v1/logs/stream`

- Query: `initial` (0–2000, default 200), `after` (optional токен
  `<session_id>:<seq>`).
- `Last-Event-ID` имеет приоритет над `after`; это использует авто-
  переподключение `EventSource`.
- Токен `id:` каждого `log`-события — `<session_id>:<seq>`, а не голый `seq`,
  чтобы после рестарта процесса старый `Last-Event-ID` не был принят за
  продолжение новой сессии.
- Response: `text/event-stream`, `Cache-Control: no-cache`,
  `X-Accel-Buffering: no`.
- События:
  - `hello`: метаданные буфера (`session_id`, `pid`, `started_at`,
    `buffer_size`, `oldest_seq`, `latest_seq`);
  - `log`: одна запись; поле `id:` равно `<session_id>:<seq>`;
  - `reset`: разрыв истории (`reason: "buffer_overflow"` или
    `"new_session"`, `oldest_seq`, `latest_seq`), затем отдаётся текущий буфер;
  - `dropped`: `{count}` — сколько событий потерял медленный подписчик;
  - комментарий `: keep-alive`.
- Без `after`/`Last-Event-ID` (или при неразборчивом токене): `hello` +
  последние `initial` записей + live.
- Токен другой сессии (после рестарта процесса): `hello` + `reset`
  (`reason: "new_session"`) + весь текущий буфер + live. Клиент по `hello` с
  другим `session_id` и по `reset` очищает ленту и сбрасывает дедупликацию.
- С токеном текущей сессии и `after` внутри буфера: `hello` + записи
  с `seq > after` + live.
- Разрыв определяется строго как `after < oldest_seq - 1`. Случай
  `after == oldest_seq - 1` — непрерывный: буфер начинается сразу за
  последней известной клиенту записью, `reset` не отправляется.
- `after >= latest_seq`: `hello` + live (без backlog).
- Пустой буфер: `hello` с `oldest_seq = latest_seq = null`, затем live; `reset`
  не отправляется, потому что терять нечего.
- Отключение клиента: генератор отменяется, подписка снимается в `finally`.
- Endpoint не логируется ни access-логом capture, ни собственным логгером.
- Авторизации нет, как и у остального внутреннего API; в контракте отмечено,
  что раздел не следует публиковать наружу.

`GET /api/v1/logs/history` нужен для API-потребителей, тестов и возможного
«показать более раннее»; веб-страница строит начальный вид из backlog самого
SSE-потока, чтобы не было гонки между отдельным запросом истории и подпиской.

### Frontend

- `frontend/src/views/Logs.vue` — страница:
  - шапка: статус подключения, пауза/возобновление, автоскролл, UTC/локальное
    время, очистка, копирование;
  - панель фильтров: минимальный уровень (`DEBUG и выше` — все захваченные
    записи, `INFO и выше` по умолчанию, `WARNING и выше`, `ERROR и выше`,
    `CRITICAL`), логгер (select из встреченных имён + «Все»), `job_id`
    (текст), поиск (текст);
  - лента строк: время, уровень (цветовой бейдж), логгер, `job_id`, сообщение;
    для записи с `exc_text` — раскрываемый блок трейсбека;
  - баннеры: пауза, «переподключение…», потеря истории (`reset`), потерянные
    события (`dropped`), ошибка соединения;
  - кнопка «вниз» при отключённом автоскролле и счётчик новых строк.
- `frontend/src/api/logs.ts`:
  - `fetchLogHistory(params)` — типизированный вызов history;
  - `openLogStream({initial, after, handlers})` — обёртка над `EventSource`,
    возвращает объект с `close()`; обработчики `onEntry`, `onHello`, `onReset`,
    `onDropped`, `onStatus`.
- `frontend/src/views/logsFilters.ts` — чистые функции: ранжирование уровней,
  `matchesLogFilters(entry, filters)`, `formatLogTime(iso, timezone)`,
  `formatLogLine(entry, timezone)`; покрываются отдельными unit-тестами.
- `frontend/src/types/api.ts` — `LogLevel`, `LogEntry`, `LogHistoryResponse`,
  `LogStreamHello`, `LogResetEvent`.
- `frontend/src/router/index.ts` — маршрут `/logs` (`name: 'logs'`).
- `frontend/src/components/AppNav.vue` — пункт `nav.logs` (рядом с DB Admin).
- `frontend/src/views/HomePage.vue` — плитка `/logs` с `logs.title/subtitle`.
- `frontend/src/i18n/locales/{en,ru}.json` — одинаковый набор ключей `nav.logs`
  и `logs.*` (заголовки, статусы, фильтры, кнопки, пустые состояния, уровни,
  подсказки, ошибки).
- Видимая часть хранится в ограниченном клиентском буфере (5000 записей);
  при переполнении старые строки отбрасываются, счётчик показывается в UI.
- Пауза: записи продолжают поступать в клиентский буфер, но отображение
  фиксируется на `seq` момента паузы; при возобновлении показывается всё
  накопленное, счётчик новых строк сбрасывается.
- Автоскролл включён по умолчанию; ручная прокрутка вверх его выключает,
  кнопка «вниз» включает обратно и прокручивает к концу.
- Поиск/фильтры применяются на клиенте к буферу, поэтому переключение не рвёт
  SSE. Серверные фильтры history используются API-потребителями и тестами.
- `Last-Event-ID` обрабатывает сам `EventSource`; клиент дополнительно
  дедуплицирует по `seq`, а при `reset` очищает ленту и показывает баннер.
  На `hello` с новым `session_id` клиент также очищает ленту и сбрасывает
  дедупликацию — это защита от старого `Last-Event-ID` после рестарта процесса,
  когда `seq` начинается заново.

### Наблюдаемые состояния страницы

```
[● Live] [Pause] [Autoscroll] [UTC ▾] [Level: INFO+ ▾] [Logger: All ▾]
[job id ________] [Search ________________] [Copy] [Clear]

2026-11-30T09:57:32.123Z  INFO     service          [job=8c7...]  Job 8c7... completed
2026-11-30T09:57:33.001Z  WARNING  resolver.llm     LLM attempt failed ...   [traceback ▸]
```

- `DEBUG` — приглушённый; `INFO` — обычный; `WARNING` — жёлтый; `ERROR` —
  красный; `CRITICAL` — красный и жирный.
- «Автоскролл выключен» появляется после ручной прокрутки; кнопка «вниз»
  возвращает следование за потоком.
- «Переподключение…» показывается при `EventSource` error; после `open` статус
  снова live.
- «История обрезана» показывается после `reset`, «Потеряно N событий» — после
  `dropped`.

### Уровни, время, доступ

- Фильтр уровня — минимальный: выбор `INFO` означает «INFO и выше» (INFO,
  WARNING, ERROR, CRITICAL), выбор `ERROR` — «ERROR и выше» (ERROR, CRITICAL).
  По умолчанию `INFO и выше`. Произвольные наборы уровней не поддерживаются:
  для диагностики важнее не скрыть более серьёзные события, а редкие срезы
  делаются поиском и фильтром логгера.
- `DEBUG и выше` (он же «все захваченные записи») виден только если
  `AppSettings.log_level=DEBUG`: capture не поднимает уровень логирования и не
  создаёт записи, которые приложение не генерирует. Страница показывает
  подсказку о текущем уровне захвата и ссылку в Настройки, чтобы отсутствие
  DEBUG не выглядело ошибкой UI.
- Время хранится в UTC ISO-ms `Z`; UI по умолчанию показывает UTC, переключатель
  переводит в локальное время браузера и сохраняет выбор в `localStorage`.
- Авторизация не добавляется. UI и API уже внутренние; в документации
  фиксируется, что `/api/v1/logs/*` не должен быть доступен извне.

### Спецификации и документация

- `specs/contracts/api-contract.md` — новые endpoints, формат SSE, параметры,
  отсутствие авторизации и ограничение одного процесса.
- `specs/architecture/layers.md` — `LogBuffer`, capture-handler, порядок
  фильтров, исключение `/api/v1/logs`, single-process оговорка; `routes/logs.py`
  в списке API Layer; `Logs.vue`/`api/logs.ts` в Web UI Layer.
- `specs/domains/web-ui.md` — страница «Логи», навигация, инварианты, тесты.
- `specs/INDEX.md` — отображение «View logs in the web UI» → contract, layers,
  web-ui; обновить количество страниц.
- `README.md` — как открыть раздел, что история живёт до рестарта, что
  `db`/`searxng` появятся только после сессии C, как ведёт себя переподключение.

## Тесты

**Backend**

- `tests/test_log_buffer.py`:
  - `LogCaptureHandler` получает уже очищенную запись: секрет в `msg`, `args`
    и исключении не попадает в `LogEntry.message`/`exc_text`;
  - `record.exc_text` предпочитается сырому `exc_info`; в `LogEntry` нет
    exception-объекта;
  - `LogCaptureFilter` отбрасывает `purl_resolver.routes.logs` и
    `uvicorn.access` `/api/v1/logs/*`, но пропускает `/api/v1/jobs`;
  - вытеснение по `maxlen`, монотонный `seq`, `history` с фильтрами;
  - `subscribe` отдаёт backlog и live-записи, `unsubscribe` снимает очередь;
  - разрыв (`after < oldest_seq - 1`) даёт `reset` с `buffer_overflow`;
  - граница `after == oldest_seq - 1` не даёт `reset`;
  - токен другой сессии даёт `reset` с `new_session` и текущий буфер;
  - пустой буфер даёт `null`-границы без `reset`; `seq` начинается с 1;
  - переполнение очереди подписчика увеличивает `dropped`;
  - `emit` из отдельного потока доставляет запись в loop.
- `tests/test_routes_logs.py`:
  - history: фильтры по уровню/логгеру/`job_id`/`q`, `limit`, метаданные;
  - stream: формат `text/event-stream`, `hello`, `log` с `id`
    `<session_id>:<seq>`, порядок backlog → live, `after`/`Last-Event-ID`,
    `reset` для `buffer_overflow` и `new_session`, отмена клиента;
  - SSE-генератор тестируется напрямую (без бесконечного TestClient), endpoint
    history — через TestClient.
- `tests/test_logging_config.py` (дополнение):
  - `access_request_target` из args и из уже отрендеренной строки;
  - stdout по-прежнему подавляет `/health`/статику после того, как
    capture-handler отредактировал запись;
  - capture-handler не дублируется при повторной установке и переживает
    `configure_logging`.
- `tests/test_main.py` (при необходимости): capture-handler установлен в
  `lifespan` и снят после shutdown.

**Frontend**

- `frontend/src/views/logsFilters.test.ts` — минимальный уровень (`INFO`
  включает WARNING/ERROR/CRITICAL и исключает DEBUG), фильтры, поиск,
  форматирование UTC/локального времени, формат строки для копирования.
- `frontend/src/views/Logs.test.ts` — mocked `../api/logs`:
  - открытие потока с `initial=200`;
  - рендер `log`-события и `exc_text`;
  - фильтры по уровню, логгеру, `job_id`, поиску;
  - пауза/возобновление, счётчик новых строк;
  - очистка и копирование;
  - `reset`/`dropped`/статусы подключения;
  - переключение UTC/локальное время.
- i18n: одинаковый набор ключей `logs.*` в `en.json` и `ru.json` (проверяется
  при ревью диффа; отдельный тест не требуется).

## Definition of Done

- `SKIP_E2E=1 .venv/bin/python -m pytest -q` зелёный; `ruff check` без новых
  замечаний.
- `npm --prefix frontend run test` зелёный; `npm --prefix frontend run build`
  успешен.
- В браузере `/logs` открывает живой поток, новые записи появляются без
  перезагрузки; пауза, автоскролл, фильтры, поиск, очистка и копирование
  работают.
- `Last-Event-ID`/`after` не дают дублей; при переполнении буфера показывается
  разрыв истории, а не ложная непрерывность.
- Запись с `api_key`, `Authorization` или паролем в `args`/трейсбеке не содержит
  секрета в UI; это закреплено backend-тестом.
- `/health`, статика и `/api/v1/logs/*` не попадают в UI; прочие access-логи
  видны.
- При `log_level=DEBUG` фильтр «DEBUG» показывает debug-записи; при `INFO` их
  нет.
- `db`/`searxng` в UI отсутствуют; спеки и README объясняют, что это сессия C.
- Существующие страницы, API и тесты не сломаны.

## Что остаётся строителю

- Точная вёрстка и CSS ленты, цвета уровней (в рамках существующих CSS-
  переменных), ширина колонок и поведение на узких экранах.
- Точные формулировки i18n и названия кнопок.
- Реализация select для логгера: список наблюдаемых имён с «Все» или
  комбинируемый ввод; список должен обновляться по мере появления логгеров.
- Задержка/debounce поиска (или её отсутствие) при вводе.
- Точный текст баннеров о разрыве/потере событий и поведение счётчика.
- Нужен ли жест «показать более раннее» через history сверх 200 начальных
  записей; в текущем объёме не обязателен.
- Точные константы клиентского буфера (предложено 5000) и момент отбрасывания.
- Формат отображения `job_id` (полный или сокращённый) при сохранении полного
  значения в `title`/копировании.
