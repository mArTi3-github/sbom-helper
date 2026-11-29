# Единый формат логов и защита секретов — план реализации

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Привести логи sbom-helper к единому формату, исключить утечки токенов, убрать шум и добавить полезные события; для `db`/`searxng` — только UTC и снижение шума без изменения их формата.

**Architecture:** Новый модуль `logging_config.py` конфигурирует root и uvicorn-логгеры одним handler'ом: `RedactingFilter` чистит `LogRecord`, `ContextFilter` добавляет короткое имя логгера и `[job=...]` из `ContextVar`, `NoiseFilter` режет `/health` и статику из access-лога, `RedactingFormatter` даёт UTC-таймстемп и страхует итоговую строку. `main.py` делает bootstrap-настройку на импорте и повторную — в `lifespan` по сохранённому `log_level`. Остальные правки — уровни/сообщения в существующих логгерах и штатная конфигурация `db`/`searxng`.

**Tech Stack:** Python 3.11+, FastAPI, uvicorn, httpx, pytest, Docker Compose, PostgreSQL 16, SearXNG.

**Spec:** `docs/superpowers/specs/2026-11-29-logging-format-and-secrets-design.md`

## Global Constraints

- Стиль: `from __future__ import annotations`, строки ≤ 100 символов (`ruff`), аннотации типов.
- Один handler пишет в `sys.stdout`; один формат для root, `uvicorn`, `uvicorn.error`, `uvicorn.access`.
- Таймстемп: UTC, ISO-8601 с миллисекундами и `Z`.
- Редакция секретов обязательна для `record.msg`, строковых `record.args`, `exc_text`/трейсбеков и итоговой строки.
- Секреты не логируются ни в каком уровне, включая DEBUG: `api_key`, `token`, `secret`, `password`, `Authorization`, пароль в DSN.
- Не маскировать PURL и 40-hex commit SHA; не подавлять сам факт ошибки.
- `GET/PATCH /api/v1/settings` и поле `log_level` не меняются; смена уровня применяется без перезапуска.
- Не менять формат stdout `db`/`searxng`; только их штатная конфигурация (UTC, шум). Межконтейнерный pipeline — не в этой сессии.
- Не логировать тела запросов/ответов; не добавлять JSON-логи, файлы и ротацию.
- Проверки: `SKIP_E2E=1 .venv/bin/python -m pytest -q`, `ruff check`; e2e при недоступной сети можно пропускать.
- Каждая задача завершается локальным коммитом (push/merge — только по просьбе).

## Review Focus

- Секрет внутри `httpx.HTTPStatusError` или трейсбека: должен маскироваться, а не только в URL-строках (Task 1, Task 2).
- Секрет, переданный как `record.args` (например, URL с `api_key`): должен исчезать из `record.getMessage()` и из записи, перехваченной in-process handler'ом (Task 2).
- Access-фильтр: отбрасывает только GET `/health` и статику, но не `/api/...`, не `/healthcheck` и не не-GET запросы (Task 4).
- Повторный `configure_logging` (PATCH настроек) не должен плодить handlers и не должен удалять сторонние root-handlers, включая pytest `caplog` (Task 4).
- `job_id` из `ContextVar` не должен протекать в параллельные задачи без контекста (Task 3).

---

### Task 1: Примитивы редакции `redact_text` и `redact_url`

**Files:**
- Create: `src/purl_resolver/logging_config.py`
- Create/Modify: `tests/test_logging_config.py`

**Interfaces:**
- Produces:
  - `redact_text(text: str) -> str`
  - `redact_url(url: str | None) -> str | None`

- [ ] **Step 1: Написать падающие тесты**

```python
# tests/test_logging_config.py
from __future__ import annotations

from purl_resolver.logging_config import redact_text, redact_url


def test_redacts_api_key_in_query() -> None:
    url = (
        "https://packages.ecosyste.ms/api/v1/packages/lookup"
        "?purl=pkg%3Abitnami%2Fpython&api_key=SECRET123"
    )
    out = redact_text(url)
    assert "SECRET123" not in out
    assert "purl=pkg%3Abitnami%2Fpython" in out
    assert "api_key=***" in out


def test_redacts_http_status_error_text() -> None:
    text = (
        "Client error '401 Unauthorized' for url "
        "'https://libraries.io/api/GitHub/pip?api_key=SECRET123'"
    )
    out = redact_text(text)
    assert "SECRET123" not in out
    assert "401 Unauthorized" in out


def test_redacts_authorization_bearer() -> None:
    out = redact_text("Authorization: Bearer abc.def.ghi")
    assert "abc.def.ghi" not in out


def test_redacts_json_secret_fields() -> None:
    out = redact_text('{"api_key": "SECRET123", "name": "x"}')
    assert "SECRET123" not in out
    assert '"name": "x"' in out


def test_keeps_purl_and_commit_sha() -> None:
    sha = "a" * 40
    text = f"pkg:deb/debian/coreutils https://github.com/x/y/commit/{sha}"
    assert redact_text(text) == text


def test_redact_url_strips_userinfo() -> None:
    assert redact_url("postgresql://sbom:pw@db:5432/sbom") == "postgresql://db:5432/sbom"


def test_redact_url_without_userinfo_unchanged() -> None:
    url = "https://github.com/psf/requests"
    assert redact_url(url) == url
```

- [ ] **Step 2: Прогнать, убедиться что падает**

Run: `.venv/bin/python -m pytest tests/test_logging_config.py -q`
Expected: FAIL — `ModuleNotFoundError: No module named 'purl_resolver.logging_config'`.

- [ ] **Step 3: Реализовать примитивы в `logging_config.py`**

```python
from __future__ import annotations

import re
from urllib.parse import urlsplit, urlunsplit

_SECRET_NAME = r"(?:api[_-]?key|access[_-]?token|token|secret|password|passwd|pwd)"

_JSON_RE = re.compile(
    rf'(?i)("(?:{_SECRET_NAME}|authorization)"\s*:\s*)"[^"]*"'
)
_AUTH_RE = re.compile(
    r"(?i)\b(authorization)\b(\s*[=:]\s*)(?:bearer\s+)?[^\s,;\"']+"
)
_BEARER_RE = re.compile(r"(?i)\bBearer\s+[A-Za-z0-9._~+/\-]+=*")
_KV_RE = re.compile(
    rf"(?i)\b({_SECRET_NAME})\b(\s*[=:]\s*)([\"']?)([^&\s\"',;]+)\3"
)
_USERINFO_RE = re.compile(r"(?i)([a-z][a-z0-9+.\-]*://)[^/\s:@]+(?::[^@\s/]+)?@")


def redact_text(text: str) -> str:
    if not text:
        return text
    text = _JSON_RE.sub(r'\1"***"', text)
    text = _AUTH_RE.sub(r"\1\2***", text)
    text = _BEARER_RE.sub("Bearer ***", text)
    text = _KV_RE.sub(r"\1\2\3***\3", text)
    text = _USERINFO_RE.sub(r"\1", text)
    return text


def redact_url(url: str | None) -> str | None:
    if not url:
        return url
    try:
        parts = urlsplit(url)
    except ValueError:
        return "<invalid-url>"
    if parts.username is None and parts.password is None:
        return url
    host = parts.hostname or ""
    try:
        port = parts.port
    except ValueError:
        port = None
    if port is not None:
        host = f"{host}:{port}"
    return urlunsplit((parts.scheme, host, parts.path, parts.query, parts.fragment))
```

- [ ] **Step 4: Прогнать тесты**

Run: `.venv/bin/python -m pytest tests/test_logging_config.py -q`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add src/purl_resolver/logging_config.py tests/test_logging_config.py
git commit -m "feat(logging): add secret redaction primitives"
```

---

### Task 2: `RedactingFilter` — редакция на уровне `LogRecord`

**Files:**
- Modify: `src/purl_resolver/logging_config.py`
- Modify: `tests/test_logging_config.py`

**Interfaces:**
- Consumes: `redact_text` (Task 1).
- Produces: `class RedactingFilter(logging.Filter)`; `RedactingFilter().filter(record) -> bool` мутирует `record.msg`, `record.args`, `record.exc_text`.

- [ ] **Step 1: Написать падающие тесты**

```python
# tests/test_logging_config.py (добавить)
import logging
import sys

from purl_resolver.logging_config import RedactingFilter


def test_redacting_filter_masks_args() -> None:
    record = logging.LogRecord(
        "x", logging.INFO, __file__, 1, "url=%s",
        ("https://libraries.io/api/GitHub/pip?api_key=SECRET123",), None,
    )
    RedactingFilter().filter(record)
    assert "SECRET123" not in record.getMessage()


def test_redacting_filter_masks_exception_text() -> None:
    try:
        raise RuntimeError("bad https://libraries.io/api/GitHub/pip?api_key=SECRET123")
    except RuntimeError:
        record = logging.LogRecord(
            "x", logging.ERROR, __file__, 1, "failed", (), sys.exc_info(),
        )
    RedactingFilter().filter(record)
    assert record.exc_text is not None
    assert "SECRET123" not in record.exc_text
```

- [ ] **Step 2: Прогнать, убедиться что падает**

Run: `.venv/bin/python -m pytest tests/test_logging_config.py -q`
Expected: FAIL — `ImportError: cannot import name 'RedactingFilter'`.

- [ ] **Step 3: Реализовать фильтр**

```python
# logging_config.py, после импортов добавить
import logging
import traceback


class RedactingFilter(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        record.msg = redact_text(str(record.msg))
        record.args = _redact_args(record.args)
        if record.exc_info and not record.exc_text:
            text = "".join(traceback.format_exception(*record.exc_info))
            record.exc_text = redact_text(text)
        return True


def _redact_args(args: object) -> object:
    if isinstance(args, tuple):
        return tuple(_redact_arg(a) for a in args)
    if isinstance(args, list):
        return [_redact_arg(a) for a in args]
    if isinstance(args, dict):
        return {k: _redact_arg(v) for k, v in args.items()}
    return args


def _redact_arg(value: object) -> object:
    return redact_text(value) if isinstance(value, str) else value
```

- [ ] **Step 4: Прогнать тесты**

Run: `.venv/bin/python -m pytest tests/test_logging_config.py -q`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add src/purl_resolver/logging_config.py tests/test_logging_config.py
git commit -m "feat(logging): redact secrets at LogRecord level"
```

---

### Task 3: `job_context`, `ContextFilter`, `RedactingFormatter`

**Files:**
- Modify: `src/purl_resolver/logging_config.py`
- Modify: `tests/test_logging_config.py`

**Interfaces:**
- Produces:
  - `job_context(job_id: str)` — контекстный менеджер; `current_job_id() -> str | None`.
  - `class ContextFilter(logging.Filter)` — выставляет `record.job_part`, `record.logger_short`.
  - `class RedactingFormatter(logging.Formatter)` — формат `%(asctime)s  %(levelname)-8s  %(logger_short)s%(job_part)s  %(message)s`; `formatTime` → UTC ISO-ms `Z`; `format()` дополнительно применяет `redact_text`.

- [ ] **Step 1: Написать падающие тесты**

```python
# tests/test_logging_config.py (добавить)
import asyncio
import re

import pytest

from purl_resolver.logging_config import (
    ContextFilter,
    RedactingFormatter,
    current_job_id,
    job_context,
)


def test_formatter_utc_timestamp_and_job() -> None:
    formatter = RedactingFormatter()
    record = logging.LogRecord(
        "purl_resolver.service", logging.INFO, __file__, 1, "hello", (), None,
    )
    with job_context("j1"):
        ContextFilter().filter(record)
    out = formatter.format(record)
    assert re.match(
        r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}\.\d{3}Z\s+INFO\s+"
        r"service \[job=j1\]\s+hello$",
        out,
    )


def test_formatter_strips_purl_resolver_prefix() -> None:
    formatter = RedactingFormatter()
    record = logging.LogRecord(
        "purl_resolver.resolver.ecosystems", logging.INFO, __file__, 1, "hi", (), None,
    )
    ContextFilter().filter(record)
    assert "resolver.ecosystems" in formatter.format(record)


@pytest.mark.asyncio
async def test_job_context_isolated_between_tasks() -> None:
    async def with_ctx() -> str | None:
        with job_context("job-a"):
            await asyncio.sleep(0)
            return current_job_id()

    async def without_ctx() -> str | None:
        await asyncio.sleep(0)
        return current_job_id()

    assert await asyncio.gather(with_ctx(), without_ctx()) == ["job-a", None]
```

- [ ] **Step 2: Прогнать, убедиться что падает**

Run: `.venv/bin/python -m pytest tests/test_logging_config.py -q`
Expected: FAIL — `ImportError` на новые имена.

- [ ] **Step 3: Реализовать контекст и форматтер**

```python
# logging_config.py, добавить импорты
from contextlib import contextmanager
from contextvars import ContextVar
from datetime import datetime, timezone
from typing import Iterator

_job_id: ContextVar[str | None] = ContextVar("sbom_helper_job_id", default=None)


@contextmanager
def job_context(job_id: str) -> Iterator[None]:
    token = _job_id.set(job_id)
    try:
        yield
    finally:
        _job_id.reset(token)


def current_job_id() -> str | None:
    return _job_id.get()


class ContextFilter(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        job_id = getattr(record, "job_id", None) or _job_id.get()
        record.job_part = f" [job={job_id}]" if job_id else ""
        name = record.name
        if name.startswith("purl_resolver."):
            name = name[len("purl_resolver."):]
        record.logger_short = name
        return True


class RedactingFormatter(logging.Formatter):
    def __init__(self) -> None:
        super().__init__(
            "%(asctime)s  %(levelname)-8s  %(logger_short)s%(job_part)s  %(message)s"
        )

    def formatTime(self, record: logging.LogRecord, datefmt: str | None = None) -> str:
        ts = datetime.fromtimestamp(record.created, tz=timezone.utc)
        return ts.isoformat(timespec="milliseconds").replace("+00:00", "Z")

    def format(self, record: logging.LogRecord) -> str:
        record.job_part = getattr(record, "job_part", "")
        record.logger_short = getattr(record, "logger_short", record.name)
        return redact_text(super().format(record))
```

- [ ] **Step 4: Прогнать тесты**

Run: `.venv/bin/python -m pytest tests/test_logging_config.py -q`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add src/purl_resolver/logging_config.py tests/test_logging_config.py
git commit -m "feat(logging): add job context and unified formatter"
```

---

### Task 4: `NoiseFilter` и `configure_logging`

**Files:**
- Modify: `src/purl_resolver/logging_config.py`
- Modify: `tests/test_logging_config.py`

**Interfaces:**
- Produces:
  - `class NoiseFilter(logging.Filter)` — отбрасывает GET `/health`, `/assets/*`, `/logo_*`, `/favicon.ico` из `uvicorn.access`.
  - `configure_logging(level: int | str) -> None` — идемпотентная настройка root/uvicorn/httpx; собственный handler помечен атрибутом `_sbom_helper_handler`.

- [ ] **Step 1: Написать падающие тесты**

```python
# tests/test_logging_config.py (добавить)
import logging

from purl_resolver.logging_config import NoiseFilter, configure_logging


def _access_record(method: str, path: str) -> logging.LogRecord:
    return logging.LogRecord(
        "uvicorn.access", logging.INFO, __file__, 1,
        '%s - "%s %s HTTP/%s" %d',
        ("127.0.0.1:1", method, path, "1.1", 200), None,
    )


def test_noise_filter_drops_health_and_static() -> None:
    f = NoiseFilter()
    assert f.filter(_access_record("GET", "/health")) is False
    assert f.filter(_access_record("GET", "/assets/index.js")) is False
    assert f.filter(_access_record("GET", "/logo_64x64.png")) is False
    assert f.filter(_access_record("GET", "/favicon.ico")) is False


def test_noise_filter_keeps_api_and_post() -> None:
    f = NoiseFilter()
    assert f.filter(_access_record("GET", "/api/v1/jobs/abc")) is True
    assert f.filter(_access_record("GET", "/api/v1/resolve/batch")) is True
    assert f.filter(_access_record("POST", "/health")) is True
    assert f.filter(_access_record("GET", "/healthcheck")) is True


@pytest.fixture
def restore_logging():
    root = logging.getLogger()
    handlers = list(root.handlers)
    level = root.level
    names = ("uvicorn", "uvicorn.error", "uvicorn.access", "httpx", "httpcore", "asyncio")
    saved = {
        n: (logging.getLogger(n).level, logging.getLogger(n).propagate, list(logging.getLogger(n).handlers))
        for n in names
    }
    yield
    root.handlers = handlers
    root.setLevel(level)
    for n, (lvl, propagate, hs) in saved.items():
        lg = logging.getLogger(n)
        lg.setLevel(lvl)
        lg.propagate = propagate
        lg.handlers = hs


def test_configure_logging_sets_levels(restore_logging) -> None:
    configure_logging("INFO")
    assert logging.getLogger().level == logging.INFO
    assert logging.getLogger("httpx").level == logging.WARNING
    access = logging.getLogger("uvicorn.access")
    assert access.propagate is True
    assert access.handlers == []


def test_configure_logging_is_idempotent(restore_logging) -> None:
    configure_logging("INFO")
    configure_logging("INFO")
    marked = [
        h for h in logging.getLogger().handlers
        if getattr(h, "_sbom_helper_handler", False)
    ]
    assert len(marked) == 1


def test_configure_logging_preserves_foreign_root_handler(restore_logging) -> None:
    foreign = logging.NullHandler()
    logging.getLogger().addHandler(foreign)
    try:
        configure_logging("INFO")
        assert foreign in logging.getLogger().handlers
    finally:
        logging.getLogger().removeHandler(foreign)
```

- [ ] **Step 2: Прогнать, убедиться что падает**

Run: `.venv/bin/python -m pytest tests/test_logging_config.py -q`
Expected: FAIL — `ImportError` на `NoiseFilter`/`configure_logging`.

- [ ] **Step 3: Реализовать фильтр и конфигурацию**

```python
# logging_config.py, добавить
import sys

_STATIC_PREFIXES = ("/assets/", "/logo_")
_STATIC_PATHS = frozenset({"/favicon.ico"})
_HANDLER_MARKER = "_sbom_helper_handler"


class NoiseFilter(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        if record.name != "uvicorn.access" or not record.args:
            return True
        try:
            method = record.args[1]
            path = str(record.args[2]).split("?", 1)[0]
        except (IndexError, TypeError):
            return True
        if method != "GET":
            return True
        if path == "/health" or path in _STATIC_PATHS or path.startswith(_STATIC_PREFIXES):
            return False
        return True


def configure_logging(level: int | str) -> None:
    root = logging.getLogger()
    root.setLevel(level)
    for handler in list(root.handlers):
        if getattr(handler, _HANDLER_MARKER, False):
            root.removeHandler(handler)

    handler = logging.StreamHandler(sys.stdout)
    setattr(handler, _HANDLER_MARKER, True)
    handler.addFilter(RedactingFilter())
    handler.addFilter(ContextFilter())
    handler.addFilter(NoiseFilter())
    handler.setFormatter(RedactingFormatter())
    root.addHandler(handler)

    for name in ("uvicorn", "uvicorn.error", "uvicorn.access"):
        lg = logging.getLogger(name)
        lg.handlers = []
        lg.propagate = True
        lg.setLevel(level)

    for name in ("httpx", "httpcore", "asyncio"):
        logging.getLogger(name).setLevel(logging.WARNING)
```

- [ ] **Step 4: Прогнать тесты**

Run: `.venv/bin/python -m pytest tests/test_logging_config.py -q`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add src/purl_resolver/logging_config.py tests/test_logging_config.py
git commit -m "feat(logging): configure uvicorn/httpx and filter access noise"
```

---

### Task 5: Подключение к приложению и стартовые логи

**Files:**
- Modify: `src/purl_resolver/main.py`
- Modify: `src/purl_resolver/routes/settings.py`
- Modify: `src/purl_resolver/settings_store.py:76`
- Modify: `src/purl_resolver/source_archive/service.py:9,115,184,288-305`
- Modify: `tests/test_settings_store.py`

**Interfaces:**
- Consumes: `configure_logging`, `redact_url` (Task 4, Task 1).
- Produces: единый формат для всех строк sbom-helper, включая ранние boot-строки; санитизированный адрес БД; стартовая сводка резолверов и флагов.

- [ ] **Step 1: Написать падающий тест на отсутствие утечки из настроек**

```python
# tests/test_settings_store.py (добавить)
import logging


def test_corrupt_settings_warning_does_not_leak_values(
    store: SettingsStore, tmp_settings_file: Path, caplog
) -> None:
    tmp_settings_file.write_text('{"llm_resolver_api_key": "SECRET123"')
    with caplog.at_level(logging.WARNING, logger="purl_resolver.settings_store"):
        store.load()
    assert "SECRET123" not in caplog.text
```

- [ ] **Step 2: Прогнать, убедиться что падает**

Run: `.venv/bin/python -m pytest tests/test_settings_store.py::test_corrupt_settings_warning_does_not_leak_values -q`
Expected: FAIL — `SECRET123` присутствует в `caplog.text` (текст `JSONDecodeError` содержит документ).

- [ ] **Step 3: Убрать текст исключения из warning**

В `settings_store.py` заменить:

```python
logger.warning("Corrupt settings file at %s, using defaults", self._path)
```

(без `%s` для `exc` и без `exc_info`).

- [ ] **Step 4: Переиспользовать `redact_url` в `source_archive`**

В `source_archive/service.py`:
- добавить `from ..logging_config import redact_url`;
- заменить три вызова `_redact_url(...)` на `redact_url(...)`;
- удалить локальную `def _redact_url(...)` и импорт `urlsplit, urlunsplit` (больше не используются).

- [ ] **Step 5: Переконфигурировать логирование в `main.py`**

1) Добавить импорт `from .logging_config import configure_logging, redact_url`.
2) Сразу после `app.include_router(router)` добавить bootstrap:

```python
configure_logging(logging.INFO)
```

3) В начале `lifespan` перенести создание stores и загрузку настроек до подключения к БД:

```python
async def lifespan(app: FastAPI):
    enable_child_subreaper()
    app.state.settings_store = SettingsStore()
    app.state.ignore_patterns_store = IgnorePatternsStore()
    app.state.sbom_fix_options_store = SbomFixOptionsStore()
    app_settings = app.state.settings_store.load()
    configure_logging(app_settings.log_level_as_int())
    pool = None
    try:
        ...
```

4) Ниже по тексту удалить дублирующие создания stores
   (`app.state.settings_store/ignore_patterns_store/sbom_fix_options_store`),
   `app_settings = app.state.settings_store.load()` и
   `logging.basicConfig(level=..., force=True)` (старые строки 60-65).
5) Санитизировать адрес БД:

```python
logger.info("Connected to PostgreSQL at %s", redact_url(storage_settings.url))
```

6) Заменить лог количества резолверов на цепочку и добавить флаги:

```python
logger.info(
    "Configured resolvers: %s",
    ", ".join(r.name for r in app.state.resolvers),
)
logger.info(
    "Feature flags: ecosystems=%s librariesio=%s depsdev=%s apk=%s llm=%s",
    app_settings.ecosystems_enabled,
    app_settings.librariesio_enabled,
    app_settings.depsdev_enabled,
    app_settings.apk_resolver_enabled,
    app_settings.llm_resolver_enabled,
)
```

- [ ] **Step 6: Переключить `_reconfigure_logging` в `routes/settings.py`**

- заменить `import logging` на `from ..logging_config import configure_logging`
  (если `logging` больше нигде в файле не используется);
- `_reconfigure_logging` должна вызывать `configure_logging(app_settings.log_level_as_int())`.

- [ ] **Step 7: Проверить wiring**

Run:
```bash
.venv/bin/python -c "import logging, purl_resolver.main as m; print(any(getattr(h, '_sbom_helper_handler', False) for h in logging.getLogger().handlers))"
```
Expected: `True`.

- [ ] **Step 8: Прогнать тесты**

Run: `.venv/bin/python -m pytest tests/test_settings_store.py tests/test_source_archive_service.py tests/test_api.py -q`
Expected: PASS.

- [ ] **Step 9: Commit**

```bash
git add src/purl_resolver/main.py src/purl_resolver/routes/settings.py \
  src/purl_resolver/settings_store.py src/purl_resolver/source_archive/service.py \
  tests/test_settings_store.py
git commit -m "feat(logging): wire unified logging into app and sanitize startup"
```

---

### Task 6: Понижение уровней шумных событий

**Files:**
- Modify: `src/purl_resolver/resolver/ecosystems.py:93`
- Modify: `src/purl_resolver/resolver/librariesio.py:77`
- Modify: `src/purl_resolver/resolver/depsdev.py:169`
- Modify: `src/purl_resolver/resolver/llm.py:214,234`
- Modify: `src/purl_resolver/resolver/purl2repo.py:56`
- Modify: `src/purl_resolver/service.py:110,166`
- Modify: `src/purl_resolver/validation_service.py:27,30`
- Modify: `src/purl_resolver/sbom_enrichment.py:114,127`
- Modify: `src/purl_resolver/url_validator.py` (см. список ниже)
- Modify: `tests/test_ecosystems_resolver.py`

**Interfaces:**
- Consumes: ничего нового.
- Produces: поэлементные успехи и ожидаемые провалы проб на DEBUG; security-сигналы и ошибки остаются WARNING.

- [ ] **Step 1: Написать падающий тест на уровень успеха ecosyste.ms**

```python
# tests/test_ecosystems_resolver.py (добавить)
import logging
import pytest


class TestResolveLogLevel:
    @pytest.mark.asyncio
    async def test_success_is_debug(self, caplog) -> None:
        import httpx
        from unittest.mock import AsyncMock, MagicMock

        mock_response = MagicMock()
        mock_response.status_code = 200
        mock_response.json.return_value = [
            {"repository_url": "https://github.com/psf/requests"}
        ]
        mock_response.raise_for_status = MagicMock()
        mock_client = AsyncMock(spec=httpx.AsyncClient)
        mock_client.get.return_value = mock_response
        r = EcosystemsResolver()
        r._client = mock_client
        with caplog.at_level(logging.DEBUG, logger="purl_resolver.resolver.ecosystems"):
            await r.resolve("pkg:pypi/requests@2.31.0")
        successes = [rec for rec in caplog.records if "resolved" in rec.getMessage()]
        assert successes and successes[-1].levelno == logging.DEBUG
```

- [ ] **Step 2: Прогнать, убедиться что падает**

Run: `.venv/bin/python -m pytest tests/test_ecosystems_resolver.py::TestResolveLogLevel -q`
Expected: FAIL — уровень `INFO`.

- [ ] **Step 3: Сменить уровни**

- `ecosystems.py:93`, `librariesio.py:77`, `depsdev.py:169`, `llm.py:214,234`,
  `purl2repo.py:56`, `service.py:110,166`, `validation_service.py:27,30`,
  `sbom_enrichment.py:114,127` — `logger.info` → `logger.debug`.
- `url_validator.py`: `logger.info` успешных проб (`:285,324,359,402,431`) и
  `logger.warning` ожидаемых провалов/таймаутов/неопределённости проб
  (`:274,282,290,297,313,321,332,348,356,367,408,435`) → `logger.debug`.
  `:474,477` уже DEBUG, их не трогаем.
- Оставить `WARNING`: `:61` (private IP), `:94` (connectivity probe), `:171`
  (subreaper), `:381,398,415,422` (private redirect/refusal), `:506`
  (unexpected exception).
- Все ошибки резолверов и `RetryHelper` остаются `WARNING`.

- [ ] **Step 4: Прогнать тесты**

Run: `.venv/bin/python -m pytest tests/test_ecosystems_resolver.py tests/test_librariesio_resolver.py tests/test_depsdev_resolver.py tests/test_llm_resolver.py tests/test_retry_helper.py tests/test_url_validator.py -q`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add src/purl_resolver/resolver src/purl_resolver/service.py \
  src/purl_resolver/validation_service.py src/purl_resolver/sbom_enrichment.py \
  src/purl_resolver/url_validator.py tests/test_ecosystems_resolver.py
git commit -m "refactor(logging): demote per-item noise to debug"
```

---

### Task 7: Жизненный цикл job и логи пайплайна

**Files:**
- Modify: `src/purl_resolver/job_manager.py`
- Modify: `src/purl_resolver/sbom_enrichment.py`
- Modify: `tests/test_job_manager.py`

**Interfaces:**
- Consumes: `job_context` (Task 3).
- Produces: `_process_job` оборачивает работу в `job_context`; логи `Job <id> started/completed/failed`, `Collected <n> components`, `Resolving <k> unique PURLs`.

- [ ] **Step 1: Написать падающий тест**

```python
# tests/test_job_manager.py (добавить в TestProcessJobProgress)
import logging

    @pytest.mark.asyncio
    async def test_process_job_logs_lifecycle(
        self, manager, mock_repo, tmp_path, caplog
    ) -> None:
        record = JobRecord(
            id="j1", type="sbom_enrich", status="queued",
            params_json=json.dumps({"remove_unresolved_no_subcomponents": False}),
        )
        mock_repo.get.return_value = record
        resolver = FakeResolver(
            resolution=Resolution(
                purl="pkg:pypi/requests@2.31.0",
                repository_url="https://github.com/psf/requests",
            ),
        )
        manager._resolution_service = PurlResolutionService(InMemoryCache(), [resolver])
        sbom = {
            "bomFormat": "CycloneDX", "specVersion": "1.6", "version": 1,
            "components": [
                {"type": "library", "name": "requests", "version": "2.31.0",
                 "purl": "pkg:pypi/requests@2.31.0"},
                {"type": "library", "name": "flask", "version": "3.0.0",
                 "purl": "pkg:pypi/flask@3.0.0"},
            ],
        }
        with caplog.at_level(logging.INFO), patch(
            "purl_resolver.job_manager.JOBS_DIR", tmp_path
        ):
            (tmp_path / "j1").mkdir(parents=True)
            (tmp_path / "j1" / "input.json").write_text(json.dumps(sbom))
            await manager._process_job("j1")

        assert "Job j1 started" in caplog.text
        assert "Job j1 completed" in caplog.text
        assert "Collected 2 components" in caplog.text
        assert "Resolving 2 unique PURLs" in caplog.text
```

- [ ] **Step 2: Прогнать, убедиться что падает**

Run: `.venv/bin/python -m pytest tests/test_job_manager.py::TestProcessJobProgress::test_process_job_logs_lifecycle -q`
Expected: FAIL — нет сообщений.

- [ ] **Step 3: Обернуть `_process_job` в контекст**

В `job_manager.py`:
- импорт `from .logging_config import job_context`;
- переименовать текущий `_process_job` в `_process_job_inner`, добавить обёртку:

```python
async def _process_job(self, job_id: str) -> None:
    with job_context(job_id):
        await self._process_job_inner(job_id)
```

- [ ] **Step 4: Добавить lifecycle-логи**

В `_process_job_inner`:
- сразу после `await self._repo.update_status(job_id, "running", started_at=_now())`
  зафиксировать `started = time.monotonic()` и залогировать
  `logger.info("Job %s started (file=%s)", job_id, record.input_filename)`;
- после успешного `update_status(..., "completed", ...)`:

```python
summary = result.report["summary"]
logger.info(
    "Job %s completed in %.1fs: found=%d not_found=%d skipped=%d removed=%d",
    job_id,
    time.monotonic() - started,
    summary["found"],
    summary["not_found"],
    summary["skipped"],
    summary["removed"],
)
```

- в `except SbomParseError` и `except Exception`:

```python
logger.warning(
    "Job %s failed after %.1fs: %s",
    job_id, time.monotonic() - started, e,
)
```

(`exc_info=True` — в общем `except Exception`).

- [ ] **Step 5: Добавить логи пайплайна**

В `sbom_enrichment.py`, в `process`:
- после `components = collect_components(sbom_data)`:
  `logger.info("Collected %d components", len(components))`;
- после формирования `unique_purls`:
  `logger.info("Resolving %d unique PURLs", len(unique_purls))`.

- [ ] **Step 6: Прогнать тесты**

Run: `.venv/bin/python -m pytest tests/test_job_manager.py tests/test_sbom_enrichment.py tests/test_sbom_integration.py -q`
Expected: PASS.

- [ ] **Step 7: Commit**

```bash
git add src/purl_resolver/job_manager.py src/purl_resolver/sbom_enrichment.py \
  tests/test_job_manager.py
git commit -m "feat(logging): add job lifecycle and pipeline progress logs"
```

---

### Task 8: Сводка batch-резолва

**Files:**
- Modify: `src/purl_resolver/routes/resolve.py`
- Modify: `tests/test_api.py`

**Interfaces:**
- Produces: `logger.info("Batch resolve: requested=%d resolved=%d unresolved=%d errors=%d archive=%s by_resolver=%s duration=%.2fs", ...)`.

- [ ] **Step 1: Написать падающий тест**

```python
# tests/test_api.py (добавить в TestResolveBatch)
import logging


def test_batch_logs_summary(client, caplog) -> None:
    with caplog.at_level(logging.INFO, logger="purl_resolver.routes.resolve"):
        client.post(
            "/api/v1/resolve/batch",
            json={"purls": ["pkg:pypi/requests@2.31.0"]},
        )
    assert "Batch resolve: requested=1 resolved=1" in caplog.text
```

- [ ] **Step 2: Прогнать, убедиться что падает**

Run: `.venv/bin/python -m pytest tests/test_api.py::TestResolveBatch::test_batch_logs_summary -q`
Expected: FAIL — строки нет.

- [ ] **Step 3: Добавить замер и лог**

В `routes/resolve.py`:
- `import time`;
- в начале `resolve_batch_endpoint` — `started = time.monotonic()`;
- перед `return JSONResponse(...)` посчитать:

```python
resolved = sum(1 for i in items if i.repository_url and i.error is None)
errors = sum(1 for i in items if i.error is not None)
unresolved = len(items) - resolved - errors
by_resolver: dict[str, int] = {}
for result in results:
    if result.response is not None and result.response.repository_url:
        name = result.response.resolver or "unknown"
        by_resolver[name] = by_resolver.get(name, 0) + 1
logger.info(
    "Batch resolve: requested=%d resolved=%d unresolved=%d errors=%d "
    "archive=%s by_resolver=%s duration=%.2fs",
    len(body.purls), resolved, unresolved, errors,
    body.find_source_archive, by_resolver, time.monotonic() - started,
)
```

- [ ] **Step 4: Прогнать тесты**

Run: `.venv/bin/python -m pytest tests/test_api.py -q`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add src/purl_resolver/routes/resolve.py tests/test_api.py
git commit -m "feat(logging): log batch resolve summary"
```

---

### Task 9: Лог изменения настроек

**Files:**
- Modify: `src/purl_resolver/routes/settings.py`
- Modify: `tests/test_api.py`

**Interfaces:**
- Produces: `logger.info("Settings updated: <comma-separated keys>")`; секретные значения не логируются.

- [ ] **Step 1: Написать падающий тест**

```python
# tests/test_api.py (добавить)
def test_patch_settings_logs_changed_keys(client, tmp_path, caplog) -> None:
    client.app.state.settings_store = SettingsStore(path=tmp_path / "settings.json")
    with caplog.at_level(logging.INFO, logger="purl_resolver.routes.settings"):
        client.patch("/api/v1/settings", json={"batch_max_items": 25})
    assert "Settings updated: batch_max_items" in caplog.text
```

- [ ] **Step 2: Прогнать, убедиться что падает**

Run: `.venv/bin/python -m pytest tests/test_api.py::test_patch_settings_logs_changed_keys -q`
Expected: FAIL.

- [ ] **Step 3: Добавить logger и лог**

В `routes/settings.py`:
- `logger = logging.getLogger(__name__)` (модульный; `import logging` вернуть, если был удалён в Task 5);
- перед сохранением:

```python
if update_data:
    logger.info("Settings updated: %s", ", ".join(sorted(update_data)))
```

- [ ] **Step 4: Прогнать тесты**

Run: `.venv/bin/python -m pytest tests/test_api.py -q`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add src/purl_resolver/routes/settings.py tests/test_api.py
git commit -m "feat(logging): log settings changes without values"
```

---

### Task 10: Гигиена `db` и `searxng`

**Files:**
- Modify: `docker-compose.yml`
- Modify: `searxng/settings.yml`
- Create: `searxng/limiter.toml`

**Interfaces:**
- Produces: Postgres пишет в UTC с информативным префиксом; SearXNG не пишет ошибки регистрации движков/contact_url/limiter. Формат строк остаётся их собственным.

- [ ] **Step 1: Добавить Postgres-настройки в compose**

В сервис `db`:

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

- [ ] **Step 2: Обновить `searxng/settings.yml`**

```yaml
use_default_settings: true
general:
  contact_url: "http://localhost/"
server:
  limiter: false
  image_proxy: true
  bind_address: "0.0.0.0"
search:
  formats:
    - html
    - json
engines:
  - name: ahmia
    disabled: true
  - name: torch
    disabled: true
```

- [ ] **Step 3: Создать `searxng/limiter.toml`**

```toml
[botdetection]
ipv4_prefix = 32
ipv6_prefix = 48
trusted_proxies = [
  '127.0.0.0/8',
  '::1',
]

[botdetection.ip_limit]
filter_link_local = false
link_token = false

[botdetection.ip_lists]
block_ip = []
pass_ip = []
pass_searxng_org = true
```

- [ ] **Step 4: Проверить конфигурацию**

Run:
```bash
docker compose config -q
```
Expected: без ошибок.

- [ ] **Step 5: Проверить на стенде**

Run:
```bash
docker compose up -d db searxng
docker compose logs --tail=80 db searxng
```
Expected: у Postgres время в UTC; у SearXNG нет `requires general.contact_url`,
`can't register engine` для `ahmia`/`torch`, `missing config file` для
`limiter.toml`. CAPTCHA-варнинги DuckDuckGo и сообщение про
`X-Forwarded-For` могут остаться (см. spec).

- [ ] **Step 6: Commit**

```bash
git add docker-compose.yml searxng/settings.yml searxng/limiter.toml
git commit -m "chore(logs): align db/searxng time and reduce noise"
```

---

### Task 11: README и спецификации

**Files:**
- Modify: `README.md` (раздел «Viewing logs»)
- Modify/Create: `specs/architecture/layers.md` или новый `specs/architecture/observability.md`
- Modify: `specs/INDEX.md`

**Interfaces:**
- Consumes: итоговое поведение Task 1-10.
- Produces: документация формата, редакции и границ (pipeline — сессия C).

- [ ] **Step 1: Обновить README**

В разделе «Viewing logs» описать:
- формат строки и UTC-таймстемп;
- что секреты (`api_key`, токены, пароли, `Authorization`) маскируются;
- `/health` и статика не попадают в access-лог;
- `log_level` меняется в Settings UI;
- `db`/`searxng` остаются в своём формате (UTC + тише), межконтейнерная
  унификация — отдельный log pipeline.

- [ ] **Step 2: Обновить спецификации**

Использовать `vibespec-update`: добавить раздел об логировании/редакции секретов
(в `specs/architecture/layers.md` или новый `specs/architecture/observability.md`)
и ссылку в `specs/INDEX.md`. Зафиксировать: единый формат только для sbom-helper;
`db`/`searxng` — гигиена; pipeline — отдельная сессия.

- [ ] **Step 3: Commit**

```bash
git add README.md specs
git commit -m "docs: document logging format and secret redaction"
```

---

### Task 12: Финальная проверка

**Files:** нет новых.

- [ ] **Step 1: Полный прогон backend-тестов**

Run: `SKIP_E2E=1 .venv/bin/python -m pytest -q`
Expected: PASS.

- [ ] **Step 2: Линтер**

Run: `.venv/bin/python -m ruff check src tests`
Expected: без новых замечаний.

- [ ] **Step 3: Проверка compose**

Run: `docker compose config -q`
Expected: без ошибок.

- [ ] **Step 4: Ручная проверка логов по DoD**

- В `docker compose logs` строки sbom-helper в едином формате с UTC/ms.
- Нет `INFO:httpx:HTTP Request:`, нет `GET /health`, нет `/assets/*`.
- `grep` по логам не находит значений `api_key`, пароля БД, `Bearer`.
- Смена `log_level` в Settings UI меняет детализацию без перезапуска.
- Видны старт с цепочкой резолверов, `Job ... started/completed`, сводка
  `Batch resolve`.

- [ ] **Step 5: Финальный коммит (если остались правки)**

```bash
git add -A
git commit -m "chore(logging): finalize unified logging session"
```
