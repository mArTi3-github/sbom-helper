# Надёжность резолверов: ключи, сетевые повторы, корректность и e2e

## Intent / Зачем

Привести цепочку резолверов sbom-helper в состояние, которому можно доверять:

1. e2e-тесты не должны стабильно пропускаться из-за одного нерабочего
   Cloudflare-адреса ecosyste.ms.
2. Настройки резолверов должны соответствовать текущим API: ключ ecosyste.ms
   должен отправляться так, как требует сервис.
3. Резолверы должны корректно обрабатывать реальные ответы: например,
   npm-ссылки deps.dev вида `git+https://...`.
4. Живые e2e-тесты должны покрывать рабочие резолверы (purl2repo, deps.dev,
   ecosyste.ms, apk, llm), а не только ecosyste.ms и Postgres.

## Goals / Non-goals / Anti-goals

**Goals**

- ecosyste.ms: отправлять ключ через `apikey` query (единственный рабочий
  вариант для публичного Packages API), использовать актуальный User-Agent с
  версией и URL репозитория, добавить повторы на уровне соединения.
- deps.dev: научить `normalize_repository_url()` понимать `git+https://`,
  `git+http://` и `git+ssh://`; покрыть тестами.
- e2e: починить существующие тесты ecosyste.ms, добавить живые тесты для
  purl2repo, deps.dev, apk и LLM; отличать «сервис недоступен» от «резолвер
  сломан».
- Обновить `docs/superpowers/specs/` и `specs/` в том же коммите, что и код.
- Повысить версию минимум на `patch` через `scripts/bump-version.sh`.

**Non-goals**

- Не добавлять новые пользовательские настройки в UI и `AppSettings`.
- Не менять порядок цепочки резолверов и архитектуру слоёв.
- Не делать e2e обязательными для быстрого прогона: они остаются opt-in через
  `--run-e2e` / `RUN_E2E=1`.
- Не публиковать SearXNG наружу и не менять `docker-compose.yml` ради e2e.
- Не переписывать `tests/e2e/run.sh` (shell-сценарий полного compose-стека) —
  он не используется pytest-набором; ограничиваемся pytest e2e.
- Не трогать libraries.io в этой сессии; резолвер планируется к удалению в
  будущем.

**Anti-goals**

- Не логировать и не коммитить API-ключи.
- Не маскировать недоступность сервиса бесконечными повторами: e2e должен
  завершаться skip только после исчерпания повторов.
- Не менять публичный контракт `/api/v1/resolve` и схемы ответов.
- Не ломать быстрый unit-прогон без сети.

## Constraints

- `data/` и `.env` в `.gitignore`; ключи хранятся в `data/settings.json` или
  передаются через переменные окружения, но не попадают в git.
- Версия проекта — `1.0.1`; источник истины — `pyproject.toml`.
  User-Agent должен строиться из `get_app_version()`, а не из строкового
  литерала.
- Публичный URL репозитория из `git remote`: `https://github.com/mArTi3-github/sbom-helper`.
- `httpx>=0.27.0`; `httpx.AsyncHTTPTransport(retries=N)` поддерживается и
  проверен на текущей версии.
- Python 3.11+, `from __future__ import annotations`, ruff, строки ≤ 100.
- E2E-тесты запускаются с хоста в `.venv`; SearXNG доступен только внутри
  compose-сети (`http://searxng:8080`). Поэтому LLM e2e с хоста допускает skip,
  а полная проверка LLM выполняется отдельным smoke-скриптом внутри контейнера
  `app`.
- Пользователь решил убрать ключ ecosyste.ms и работать анонимно (5000/час).

## Current state / Что уже установлено

- Один из двух A-адресов `packages.ecosyste.ms` (`172.67.146.2`) не завершает
  TLS-handshake; второй (`104.21.10.163`) стабильно отвечает `200`. DNS
  чередует адреса, поэтому примерно половина запросов падает по таймауту.
  Восстановление интернета на хосте эту проблему не устранило.
- `httpx.AsyncHTTPTransport(retries=2)` + `connect_timeout=5s` дали 8/8
  успешных запросов к ecosyste.ms вместо ~50% ошибок.
- Текущий код отправляет `api_key` в query; этот параметр игнорируется.
- Новый ключ ecosyste.ms работает **только** как `apikey` query:
  `x-ratelimit-tier: api_key`, `x-ratelimit-consumer: ckQQpVhC`,
  `x-ratelimit-limit: 300`. Заголовки `X-API-Key` и `apikey` публичным
  Packages API игнорируются и оставляют tier `anonymous` с лимитом 5000/час.
- С ключом лимит (300/час) ниже анонимного (5000/час). Пользователь выбрал
  убрать ключ и работать анонимно; код всё равно будет поддерживать `apikey`.
- deps.dev для npm отдаёт `git+https://github.com/...git`, а
  `normalize_repository_url()` такие URL не понимает.
- LLM-резолвер живой: SearXNG + DeepSeek + tool calling + HEAD-проверка
  работают; модель `deepseek-v4-flash` — алиас, в `/models` есть
  `deepseek-flash` и `deepseek-v4-pro`.

## Approaches

### 1. Конфигурация HTTP-клиентов и сетевые повторы

Сейчас каждый резолвер сам создаёт `httpx.AsyncClient`; `RetryHelper` отдельно
делает повторы на уровне HTTP (429/5xx/timeout). Для обхода нерабочего
Cloudflare-IP нужен `AsyncHTTPTransport(retries=2)` и короткий connect timeout.

1. **Общая фабрика `create_http_client()` — рекомендовано.** Фабрика создаёт
   настроенный клиент, но каждый резолвер по-прежнему владеет своим
   экземпляром и своим connection pool. Централизуются только транспортные
   параметры и User-Agent. Плюсы: одинаковое поведение, одно место для тестов,
   нет глобального состояния. Минусы: новый маленький модуль и indirection;
   для 3–4 мест это удобство, а не крупный архитектурный выигрыш.
2. **Правка каждого резолвера вручную.** Добавить `transport=` и короткий
   connect timeout в `EcosystemsResolver`, `DepsdevResolver` и три клиента
   `LlmResolver`. Минимальный diff, но конфигурация дублируется и легко
   расходится.
3. **Базовый класс `HttpApiResolver`.** Вынести клиент, retry и общую настройку
   в базовый класс. Меньше дублирования, но добавляет наследование и связывает
   резолверы с общим родителем; для разных API это менее гибко.
4. **Не менять прод, починить только e2e.** Наименьший риск для кода, но
   продакшн продолжит тратить полный timeout и иногда падать на плохом IP.

Не рассматривается как решение: один глобальный `AsyncClient` на всё
приложение. Он смешал бы lifecycle и connection pool разных сервисов, усложнил
закрытие и мог бы создать cross-resolver head-of-line blocking.

Выбран вариант 1: он сохраняет владение клиентом за резолвером и убирает
дублирование только там, где оно действительно мешает.

### 2. Ключ ecosyste.ms

1. **`apikey` query — выбрано.** Эмпирически это единственная форма, которую
   публичный Packages API распознаёт: tier меняется на `api_key`, consumer —
   на идентификатор аккаунта. Минус: ключ попадает в URL и может попасть в
   логи; для API-запросов без follow_redirects это приемлемо.
2. **`X-API-Key` / `apikey` header.** Документация их упоминает, но публичный
   Packages API их игнорирует (проверено с новым ключом).
3. **Оставить `api_key`.** Не работает.

Выбран вариант 1.

### 3. E2E и LLM

1. **Хостовые e2e + отдельный smoke внутри контейнера — выбрано.** Все
   сетевые резолверы проверяются с хоста; LLM e2e с хоста skip, если SearXNG
   недоступен; полная LLM-проверка выполняется одноразовым скриптом в
   контейнере `app`.
2. **Публиковать SearXNG на localhost.** Меняет compose и расширяет
   поверхность атаки ради тестов.
3. **Запускать весь e2e внутри контейнера.** В prod-образ не установлены
   dev-зависимости и тесты; потребуется отдельный образ.

Выбран вариант 1.

### 4. Хранение ключей для e2e

1. **Env > `data/settings.json` — выбрано.** В CI и на стенде можно задать
   `ECOSYSTEMS_API_KEY`, `DEEPSEEK_API_KEY`, `SEARXNG_URL`; локально тесты
   читают настройки приложения.
2. **Только `data/settings.json`.** Удобно локально, неудобно для CI.
3. **Только env.** Ломает локальный запуск без дополнительной подготовки.

Выбран вариант 1.

## Design

### Общий HTTP-клиент

Новый модуль `src/purl_resolver/resolver/http.py`:

- `build_user_agent() -> str` — `sbom-helper/<version> (+https://github.com/mArTi3-github/sbom-helper)`,
  версия из `purl_resolver.version.get_app_version()`.
- `create_http_client(*, timeout, headers=None, follow_redirects=False,
  verify=True, retries=2, connect_timeout=5.0) -> httpx.AsyncClient` —
  создаёт `httpx.AsyncHTTPTransport(retries=retries, verify=verify)` и
  `httpx.Timeout(timeout, connect=connect_timeout)`.

Это именно фабрика, а не один общий экземпляр: каждый резолвер создаёт и
закрывает свой клиент, общими остаются только параметры транспорта и
User-Agent. Клиент используется в `ecosystems.py`, `depsdev.py` и
HTTP-клиентах `llm.py` (`_client`, `_http_client`, `_fetch_client`). Для
LLM-клиента OpenAI `http_client` передаётся в `AsyncOpenAI` как раньше.

### EcosystemsResolver

- Убрать `params["api_key"]`.
- Передавать `params["apikey"]`, если ключ задан.
- Использовать `build_user_agent()` вместо `_USER_AGENT = "sbom-helper/0.1.0"`.
- Использовать `create_http_client(timeout=timeout, headers=...)`.
- Логику `select_repository_url`, rate limit и retry не менять.
- Обновить `tests/test_ecosystems_resolver.py`: проверять `apikey` в query,
  отсутствие `api_key` и формат User-Agent.

### DepsdevResolver

- В `normalize_repository_url()` снимать префикс `git+` до разбора схемы.
- Сохранить обработку `scm:`, `git://`, `ssh://`, `git@`, `http://`, `.git`,
  `/tree/`.
- Использовать `create_http_client` и `build_user_agent()`.
- Добавить unit-тесты:
  - `git+https://github.com/expressjs/express.git` → `https://github.com/expressjs/express`;
  - `git+ssh://git@github.com/foo/bar.git` → `https://github.com/foo/bar`;
  - `git+http://github.com/foo/bar` → `https://github.com/foo/bar`;
  - `https://github.com/foo/bar/tree/v1.2.3` → `https://github.com/foo/bar`.

### LlmResolver

- Передать общий HTTP-клиент в `AsyncOpenAI` и использовать
  `create_http_client` для `_http_client` и `_fetch_client`.
- Модель `deepseek-v4-flash` заменить на `deepseek-flash` в
  `data/settings.json` (не в git) и в документации/примерах, если они есть.
- Логику tool calling, SSRF-защиты и HEAD-проверки не менять.

### E2E

`tests/e2e/test_ecosystems.py`:

- Убрать module-level autouse probe (или заменить его на проверку через сам
  резолвер с повторами).
- `_resolver()`: `RetryConfig(max_attempts=3, base_cooldown_seconds=1.0)`,
  `timeout=15.0`, ключ из env/настроек.
- `_skip_if_unavailable` оставить для честного skip после исчерпания повторов.

Новый `tests/e2e/test_resolvers_live.py`:

- `purl2repo`: `pkg:pypi/requests` → GitHub URL.
- `deps.dev`: `pkg:maven/org.apache.commons/commons-lang3` и
  `pkg:npm/express` → URL (npm проверяет фикс `git+https`).
- `ecosyste.ms`: покрыт существующим файлом; отдельный тест не дублировать.
- `llm`: ключ DeepSeek + `SEARXNG_URL`; skip, если нет ключа или SearXNG
  недоступен; иначе `pkg:hex/jason` → `https://github.com/michalmuskala/jason`.

`tests/e2e/support.py`:

- `ecosystems_api_key()`, `deepseek_api_key()`, `searxng_url()`: env first,
  затем `SettingsStore` (`SETTINGS_FILE` или `./data/settings.json`).
- Никаких секретов в логах и сообщениях об ошибках.

### Документация и версия

- `docs/superpowers/specs/2026-06-05-ecosyste-ms-resolver-design.md`: заменить
  `api_key` на `apikey` query, обновить раздел Authentication.
- `specs/architecture/layers.md`: обновить описание `ecosystems.py` (UA,
  `apikey`, сетевые повторы).
- `specs/domains/purl-resolution.md`: обновить таблицу настроек ecosyste.ms
  (`apikey` query).
- `specs/decisions/0007-depsdev-as-fallback-resolver.md`: отметить
  нормализацию `git+` URL, если это важно для контракта.
- `scripts/bump-version.sh patch` → `1.0.2`; изменения
  `pyproject.toml` и `frontend/package.json` входят в коммит задачи.

## Testing

- Unit: `pytest -q` без e2e.
- E2E с хостом: `pytest -q --run-e2e` (ecosyste.ms, purl2repo, deps.dev;
  LLM skip без SearXNG).
- LLM smoke внутри контейнера:
  `docker compose exec -T app python ...` с `LlmResolver` и `pkg:hex/jason`.
- `scripts/check_specs.py`.
- Frontend: `npm --prefix frontend run test`, `npm --prefix frontend run build`
  (если менялись тексты/локали; в текущем объёме UI не меняется, но прогон
  обязателен по AGENTS.md при финальной проверке).
- `ruff` через принятый в проекте запуск (если настроен) или `python -m ruff`.

## Risks / Trade-offs

- Ключ ecosyste.ms с текущим планом даёт 300 запросов/час против 5000/час
  анонимно. Пользователь выбрал убрать ключ; код поддержит `apikey`, если
  ключ появится позже.
- `AsyncHTTPTransport(retries=2)` добавляет задержку 4–9 с при попадании на
  нерабочий IP, но избавляет от падений. Это лучше, чем 15 с timeout и skip.
- LLM e2e остаётся частично ручным из-за SearXNG в compose-сети; это
  зафиксировано в документации.

## Open inputs

- Решено: ключ ecosyste.ms убрать, работать анонимно (5000/час). Код
  поддержит `apikey`, если ключ появится позже.
- Подтверждение, что URL репозитория для User-Agent —
  `https://github.com/mArTi3-github/sbom-helper`.

## Review checklist / Решения, принятые без отдельного вопроса

- `apikey` query вместо `api_key` и вместо заголовков.
- HTTP-клиенты: общая фабрика `create_http_client` (выбрано).
- Ключ ecosyste.ms убирается; код поддерживает `apikey` для будущего ключа.
- E2E с хоста + отдельный LLM smoke в контейнере.
- Ключи для e2e: env > `data/settings.json`.
- Версия `patch` (1.0.2).
