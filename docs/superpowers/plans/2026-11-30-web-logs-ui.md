# Web Logs UI Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Добавить в веб-интерфейс раздел «Логи» с живым SSE-потоком in-process `LogRecord`, серверной историей, фильтрами, поиском, паузой, автоскроллом, копированием и безопасной редакцией секретов.

**Architecture:** Capture-handler на root-логгере переиспользует `NoiseFilter`, `LogCaptureFilter` и `RedactingFilter`, складывает очищенные записи в bounded `LogBuffer` и рассылает их SSE-подписчикам через ограниченные `asyncio.Queue`. `GET /api/v1/logs/history` отдаёт фильтруемую историю, `GET /api/v1/logs/stream` — `text/event-stream` с `session_id:seq`, backlog, heartbeat, reset и dropped. Vue-страница `/logs` держит клиентский буфер, фильтрует его локально и показывает состояния подключения.

**Tech Stack:** Python 3.11+, FastAPI, Starlette `StreamingResponse`, `logging`, `asyncio`, pytest, Vue 3, TypeScript, Vue Router, vue-i18n, EventSource, Vitest, happy-dom.

**Spec:** `docs/superpowers/specs/2026-11-30-web-logs-ui-design.md`

## Global Constraints

- Только live ring buffer; файла, ротации и истории после рестарта нет.
- Приложение считается однопроцессным; multi-worker даёт отдельный буфер на процесс, это фиксируется в контракте и спеке.
- `RedactingFilter` обязан быть подключён к capture-handler'у до сохранения/отправки записи.
- В буфер попадает только `record.getMessage()` после редакции и `record.exc_text`; сырой `record.exc_info` не сериализуется.
- Capture-handler стоит в `root.handlers` раньше stdout-handler'а и не дублируется при повторной установке/`configure_logging`.
- `NoiseFilter` должен одинаково работать с сырыми `record.args` и с уже отрендеренной строкой.
- `uvicorn.access` для `/api/v1/logs*` и логгер `purl_resolver.routes.logs` не захватываются.
- Константы: buffer 2000, initial 200, subscriber queue 500, heartbeat 15 s, client buffer 5000.
- Время — UTC ISO-8601 с миллисекундами и `Z`; UI по умолчанию UTC.
- Уровень в UI — минимальный: `DEBUG и выше`, `INFO и выше` (default), `WARNING и выше`, `ERROR и выше`, `CRITICAL`.
- Новых полей в `AppSettings` и изменений `GET/PATCH /api/v1/settings` нет.
- Стиль Python: `from __future__ import annotations`, строки ≤ 100 (`ruff`), аннотации типов.
- Frontend: Composition API, `<style scoped>`, все строки через i18n, одинаковый набор ключей в `en.json` и `ru.json`.
- Push/merge не делать; коммиты локальные, по задачам.

## Review Focus

- Старый `Last-Event-ID` после рестарта процесса: новый `seq` не должен приниматься за продолжение, а старые seq не должны глушить новые записи. Покрыто Task 4 и Task 5.
- Секрет в `args`, `msg` или исключении: capture-handler не должен сохранить его ни в `message`, ни в `exc_text`. Покрыто Task 3.
- `uvicorn.access` для `/api/v1/logs/stream`: не должен попадать в capture и создавать рекурсию/шторм. Покрыто Task 3.
- Порядок handler'ов: `RedactingFilter` в capture не должен сломать подавление `/health` и статики в stdout. Покрыто Task 1 и Task 3.
- Медленный подписчик: очередь не растёт безгранично, теряемые события считаются, разрыв истории показывается как `reset`/`dropped`. Покрыто Task 4 и Task 9.

---

### Task 1: `access_request_target` и устойчивый `NoiseFilter`

**Files:**
- Modify: `src/purl_resolver/logging_config.py`
- Test: `tests/test_logging_config.py`

**Interfaces:**
- Produces:
  - `access_request_target(record: logging.LogRecord) -> tuple[str, str, int | None] | None` — `(method, path_without_query, status)` из `args` или из отрендеренного `record.msg`.
  - `NoiseFilter` использует helper и сохраняет текущее поведение.

- [ ] **Step 1: Написать падающие тесты**

Добавить `access_request_target` в существующий импорт
`tests/test_logging_config.py` и сами тесты — после `_access_record`:

```python
from purl_resolver.logging_config import access_request_target


def test_access_target_from_args() -> None:
    record = _access_record("GET", "/health?x=1", status=500)
    assert access_request_target(record) == ("GET", "/health", 500)


def test_access_target_from_rendered_message() -> None:
    record = logging.LogRecord(
        "uvicorn.access", logging.INFO, __file__, 1,
        '127.0.0.1:1 - "GET /assets/index.js HTTP/1.1" 200', (), None,
    )
    assert access_request_target(record) == ("GET", "/assets/index.js", 200)


def test_noise_filter_drops_health_after_redaction() -> None:
    record = logging.LogRecord(
        "uvicorn.access", logging.INFO, __file__, 1,
        '127.0.0.1:1 - "GET /health HTTP/1.1" 200', (), None,
    )
    assert NoiseFilter().filter(record) is False


def test_noise_filter_keeps_api_after_redaction() -> None:
    record = logging.LogRecord(
        "uvicorn.access", logging.INFO, __file__, 1,
        '127.0.0.1:1 - "GET /api/v1/jobs/abc HTTP/1.1" 200', (), None,
    )
    assert NoiseFilter().filter(record) is True
```

- [ ] **Step 2: Прогнать, убедиться что падает**

Run: `.venv/bin/python -m pytest tests/test_logging_config.py -q`
Expected: FAIL — `ImportError: cannot import name 'access_request_target'`.

- [ ] **Step 3: Реализовать helper и переписать `NoiseFilter`**

В `logging_config.py` добавить:

```python
_ACCESS_RE = re.compile(r'"([A-Z]+)\s+(\S+?)\s+HTTP/[0-9.]+"\s+(\d{3})')


def access_request_target(
    record: logging.LogRecord,
) -> tuple[str, str, int | None] | None:
    args = record.args
    if isinstance(args, (tuple, list)) and len(args) >= 3:
        method = args[1]
        path = str(args[2]).split("?", 1)[0]
        if isinstance(method, str):
            status = args[4] if len(args) >= 5 and isinstance(args[4], int) else None
            return method, path, status
    match = _ACCESS_RE.search(str(record.msg))
    if match:
        return match.group(1), match.group(2).split("?", 1)[0], int(match.group(3))
    return None
```

`NoiseFilter.filter` заменить разбор `record.args` на вызов
`access_request_target(record)`; если helper вернул `None` — `True`. Логика
`status >= 400`, `method != "GET"` и проверки `path` остаются прежними.

- [ ] **Step 4: Прогнать тесты**

Run: `.venv/bin/python -m pytest tests/test_logging_config.py -q`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add src/purl_resolver/logging_config.py tests/test_logging_config.py
git commit -m "refactor(logging): parse access target from args or rendered line"
```

---

### Task 2: `LogEntry` и `LogBuffer` (хранение, история, метаданные)

**Files:**
- Create: `src/purl_resolver/log_buffer.py`
- Test: `tests/test_log_buffer.py`

**Interfaces:**
- Produces:
  - `LogEntry` frozen dataclass с полями `seq`, `timestamp`, `level`, `levelno`, `logger`, `job_id`, `message`, `exc_text`, `pid`; метод `to_dict() -> dict[str, object]` без `levelno`.
  - `LogBuffer(maxlen: int = 2000)` с атрибутами `session_id: str`, `started_at: str`, `pid: int`, `maxlen: int`.
  - `LogBuffer.append(record: logging.LogRecord) -> LogEntry`
  - `LogBuffer.history(limit: int = 200, level: str | None = None, logger: str | None = None, job_id: str | None = None, q: str | None = None) -> list[LogEntry]`
  - `LogBuffer.snapshot_meta() -> dict[str, object]`
  - `LEVEL_NO: dict[str, int]` для DEBUG/INFO/WARNING/ERROR/CRITICAL.

- [ ] **Step 1: Написать падающие тесты**

Создать `tests/test_log_buffer.py`:

```python
from __future__ import annotations

import logging
import re

from purl_resolver.log_buffer import LogBuffer
from purl_resolver.logging_config import job_context


def _record(
    msg: str = "hello",
    level: int = logging.INFO,
    name: str = "purl_resolver.service",
    args: tuple = (),
) -> logging.LogRecord:
    return logging.LogRecord(name, level, __file__, 1, msg, args, None)


def test_append_builds_entry_and_short_logger() -> None:
    buffer = LogBuffer()
    with job_context("j1"):
        entry = buffer.append(_record("hello"))
    assert entry.seq == 1
    assert entry.level == "INFO"
    assert entry.logger == "service"
    assert entry.job_id == "j1"
    assert entry.message == "hello"
    assert entry.exc_text is None
    assert re.match(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}\.\d{3}Z$", entry.timestamp)
    assert "levelno" not in entry.to_dict()


def test_seq_is_monotonic_and_buffer_evicts() -> None:
    buffer = LogBuffer(maxlen=3)
    for i in range(5):
        buffer.append(_record(f"m{i}"))
    entries = buffer.history(limit=10)
    assert [e.seq for e in entries] == [3, 4, 5]
    assert [e.message for e in entries] == ["m2", "m3", "m4"]


def test_history_min_level() -> None:
    buffer = LogBuffer()
    buffer.append(_record("d", logging.DEBUG))
    buffer.append(_record("i", logging.INFO))
    buffer.append(_record("w", logging.WARNING))
    buffer.append(_record("e", logging.ERROR))
    assert [e.message for e in buffer.history(level="WARNING")] == ["w", "e"]


def test_history_logger_job_and_query_filters() -> None:
    buffer = LogBuffer()
    with job_context("job-a"):
        buffer.append(_record("alpha", name="purl_resolver.service"))
    with job_context("job-b"):
        buffer.append(_record("beta", name="purl_resolver.resolver.llm"))
    result = buffer.history(logger="llm", job_id="job-b", q="BET")
    assert [e.message for e in result] == ["beta"]


def test_history_searches_exception_text() -> None:
    buffer = LogBuffer()
    record = _record("failed")
    record.exc_text = "Traceback: boom api_key=***"
    buffer.append(record)
    assert buffer.history(q="BOOM") != []


def test_history_limit_keeps_tail_in_order() -> None:
    buffer = LogBuffer()
    for i in range(5):
        buffer.append(_record(f"m{i}"))
    assert [e.message for e in buffer.history(limit=2)] == ["m3", "m4"]


def test_snapshot_meta_empty_and_filled() -> None:
    buffer = LogBuffer()
    meta = buffer.snapshot_meta()
    assert meta["oldest_seq"] is None
    assert meta["latest_seq"] is None
    assert meta["buffer_size"] == 2000
    buffer.append(_record("one"))
    meta = buffer.snapshot_meta()
    assert meta["oldest_seq"] == 1
    assert meta["latest_seq"] == 1
    assert meta["session_id"] == buffer.session_id
```

- [ ] **Step 2: Прогнать, убедиться что падает**

Run: `.venv/bin/python -m pytest tests/test_log_buffer.py -q`
Expected: FAIL — `ModuleNotFoundError: No module named 'purl_resolver.log_buffer'`.

- [ ] **Step 3: Реализовать `LogEntry` и хранилище**

Создать `src/purl_resolver/log_buffer.py`:

```python
from __future__ import annotations

import logging
import os
import threading
from collections import deque
from dataclasses import dataclass
from datetime import datetime, timezone
from uuid import uuid4

from .logging_config import current_job_id, redact_text

DEFAULT_BUFFER_SIZE = 2000
LEVEL_NO = {
    "DEBUG": logging.DEBUG,
    "INFO": logging.INFO,
    "WARNING": logging.WARNING,
    "ERROR": logging.ERROR,
    "CRITICAL": logging.CRITICAL,
}


@dataclass(frozen=True)
class LogEntry:
    seq: int
    timestamp: str
    level: str
    levelno: int
    logger: str
    job_id: str | None
    message: str
    exc_text: str | None
    pid: int

    def to_dict(self) -> dict[str, object]:
        return {
            "seq": self.seq,
            "timestamp": self.timestamp,
            "level": self.level,
            "logger": self.logger,
            "job_id": self.job_id,
            "message": self.message,
            "exc_text": self.exc_text,
            "pid": self.pid,
        }


def _timestamp(created: float) -> str:
    ts = datetime.fromtimestamp(created, tz=timezone.utc)
    return ts.isoformat(timespec="milliseconds").replace("+00:00", "Z")


def _short_logger(name: str) -> str:
    return name[len("purl_resolver."):] if name.startswith("purl_resolver.") else name


class LogBuffer:
    def __init__(self, maxlen: int = DEFAULT_BUFFER_SIZE) -> None:
        self.maxlen = maxlen
        self.session_id = uuid4().hex
        self.started_at = _timestamp(datetime.now(tz=timezone.utc).timestamp())
        self.pid = os.getpid()
        self._entries: deque[LogEntry] = deque(maxlen=maxlen)
        self._lock = threading.Lock()
        self._next_seq = 0

    def append(self, record: logging.LogRecord) -> LogEntry:
        with self._lock:
            self._next_seq += 1
            entry = LogEntry(
                seq=self._next_seq,
                timestamp=_timestamp(record.created),
                level=record.levelname,
                levelno=record.levelno,
                logger=_short_logger(record.name),
                job_id=getattr(record, "job_id", None) or current_job_id(),
                message=redact_text(record.getMessage()),
                exc_text=redact_text(record.exc_text) if record.exc_text else None,
                pid=self.pid,
            )
            self._entries.append(entry)
            return entry

    def history(
        self,
        limit: int = 200,
        level: str | None = None,
        logger: str | None = None,
        job_id: str | None = None,
        q: str | None = None,
    ) -> list[LogEntry]:
        min_level = LEVEL_NO.get((level or "").upper(), 0)
        logger_q = (logger or "").casefold()
        job_q = (job_id or "").casefold()
        text_q = (q or "").casefold()
        with self._lock:
            entries = list(self._entries)
        result = []
        for entry in entries:
            if entry.levelno < min_level:
                continue
            if logger_q and logger_q not in entry.logger.casefold():
                continue
            if job_q and job_q not in (entry.job_id or "").casefold():
                continue
            if text_q:
                haystack = f"{entry.message}\n{entry.exc_text or ''}".casefold()
                if text_q not in haystack:
                    continue
            result.append(entry)
        return result[-limit:]

    def snapshot_meta(self) -> dict[str, object]:
        with self._lock:
            entries = list(self._entries)
        return {
            "session_id": self.session_id,
            "pid": self.pid,
            "started_at": self.started_at,
            "buffer_size": self.maxlen,
            "oldest_seq": entries[0].seq if entries else None,
            "latest_seq": entries[-1].seq if entries else None,
        }
```

- [ ] **Step 4: Прогнать тесты**

Run: `.venv/bin/python -m pytest tests/test_log_buffer.py -q`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add src/purl_resolver/log_buffer.py tests/test_log_buffer.py
git commit -m "feat(logs): add bounded log buffer and history filters"
```

---

### Task 3: capture-handler, фильтр исключений и установка на root

**Files:**
- Modify: `src/purl_resolver/log_buffer.py`
- Test: `tests/test_log_buffer.py`

**Interfaces:**
- Consumes: `LogBuffer.append`, `NoiseFilter`, `RedactingFilter`, `access_request_target`.
- Produces:
  - `LogCaptureFilter(logging.Filter)`
  - `LogCaptureHandler(logging.Handler)`
  - `install_capture_handler(buffer: LogBuffer) -> LogCaptureHandler`
  - `remove_capture_handler(handler: LogCaptureHandler) -> None`
  - маркер `_sbom_log_capture = True` на handler'е.

- [ ] **Step 1: Написать падающие тесты**

Добавить в `tests/test_log_buffer.py`:

```python
import logging
import sys

import pytest

from purl_resolver.log_buffer import (
    LogBuffer,
    LogCaptureFilter,
    LogCaptureHandler,
    install_capture_handler,
    remove_capture_handler,
)
from purl_resolver.logging_config import RedactingFilter


@pytest.fixture
def restore_root_handlers():
    root = logging.getLogger()
    saved = list(root.handlers)
    yield root
    root.handlers = saved


def test_capture_handler_stores_redacted_record() -> None:
    buffer = LogBuffer()
    handler = LogCaptureHandler(buffer)
    handler.addFilter(RedactingFilter())
    try:
        raise RuntimeError("boom https://libraries.io/x?api_key=SECRET123")
    except RuntimeError:
        record = logging.LogRecord(
            "purl_resolver.service", logging.ERROR, __file__, 1,
            "failed %s", ("https://libraries.io/x?api_key=SECRET123",), sys.exc_info(),
        )
    handler.handle(record)
    entry = buffer.history(limit=1)[0]
    assert "SECRET123" not in entry.message
    assert "SECRET123" not in (entry.exc_text or "")
    assert "boom" in (entry.exc_text or "")
    assert not hasattr(entry, "exc_info")


def test_capture_filter_excludes_logs_route_and_access() -> None:
    f = LogCaptureFilter()
    access_stream = logging.LogRecord(
        "uvicorn.access", logging.INFO, __file__, 1,
        '%s - "%s %s HTTP/%s" %d',
        ("127.0.0.1:1", "GET", "/api/v1/logs/stream", "1.1", 200), None,
    )
    access_jobs = logging.LogRecord(
        "uvicorn.access", logging.INFO, __file__, 1,
        '%s - "%s %s HTTP/%s" %d',
        ("127.0.0.1:1", "GET", "/api/v1/jobs/abc", "1.1", 200), None,
    )
    own = logging.LogRecord(
        "purl_resolver.routes.logs", logging.INFO, __file__, 1, "x", (), None
    )
    assert f.filter(access_stream) is False
    assert f.filter(own) is False
    assert f.filter(access_jobs) is True


def test_install_capture_handler_is_idempotent_and_first(
    restore_root_handlers,
) -> None:
    root = restore_root_handlers
    buffer = LogBuffer()
    first = install_capture_handler(buffer)
    second = install_capture_handler(buffer)
    marked = [h for h in root.handlers if getattr(h, "_sbom_log_capture", False)]
    assert marked == [second]
    assert root.handlers[0] is second
    remove_capture_handler(second)
    assert first not in root.handlers


def test_capture_survives_configure_logging(restore_root_handlers) -> None:
    from purl_resolver.logging_config import configure_logging

    root = restore_root_handlers
    buffer = LogBuffer()
    handler = install_capture_handler(buffer)
    configure_logging("INFO")
    assert handler in root.handlers
    assert root.handlers[0] is handler
    remove_capture_handler(handler)


def test_capture_does_not_break_stdout_noise_filter(
    restore_root_handlers, capsys
) -> None:
    from purl_resolver.logging_config import configure_logging

    configure_logging("INFO")
    buffer = LogBuffer()
    handler = install_capture_handler(buffer)
    try:
        access = logging.getLogger("uvicorn.access")
        access.info(
            '%s - "%s %s HTTP/%s" %d',
            "127.0.0.1:1", "GET", "/health", "1.1", 200,
        )
        assert "/health" not in capsys.readouterr().out
        assert buffer.history() == []
    finally:
        remove_capture_handler(handler)
```

- [ ] **Step 2: Прогнать, убедиться что падает**

Run: `.venv/bin/python -m pytest tests/test_log_buffer.py -q`
Expected: FAIL — `ImportError` на `LogCaptureFilter`/`LogCaptureHandler`.

- [ ] **Step 3: Реализовать фильтр, handler и установку**

Добавить в `log_buffer.py`:

```python
from .logging_config import (
    NoiseFilter,
    RedactingFilter,
    access_request_target,
    current_job_id,
    redact_text,
)

_CAPTURE_MARKER = "_sbom_log_capture"
_EXCLUDED_LOGGERS = frozenset({
    "purl_resolver.routes.logs",
    "purl_resolver.log_buffer",
})


class LogCaptureFilter(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        if record.name in _EXCLUDED_LOGGERS:
            return False
        if record.name == "uvicorn.access":
            target = access_request_target(record)
            if target is not None and target[1].startswith("/api/v1/logs"):
                return False
        return True


class LogCaptureHandler(logging.Handler):
    def __init__(self, buffer: LogBuffer) -> None:
        super().__init__(level=logging.DEBUG)
        self.buffer = buffer

    def emit(self, record: logging.LogRecord) -> None:
        try:
            self.buffer.append(record)
        except Exception:
            self.handleError(record)


def install_capture_handler(buffer: LogBuffer) -> LogCaptureHandler:
    root = logging.getLogger()
    for handler in list(root.handlers):
        if getattr(handler, _CAPTURE_MARKER, False):
            root.removeHandler(handler)
    handler = LogCaptureHandler(buffer)
    setattr(handler, _CAPTURE_MARKER, True)
    handler.addFilter(NoiseFilter())
    handler.addFilter(LogCaptureFilter())
    handler.addFilter(RedactingFilter())
    root.handlers.insert(0, handler)
    return handler


def remove_capture_handler(handler: LogCaptureHandler) -> None:
    logging.getLogger().removeHandler(handler)
```

Порядок фильтров обязателен: `NoiseFilter` и `LogCaptureFilter` читают сырые
`args`, затем `RedactingFilter` их сворачивает.

- [ ] **Step 4: Прогнать тесты**

Run: `.venv/bin/python -m pytest tests/test_log_buffer.py tests/test_logging_config.py -q`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add src/purl_resolver/log_buffer.py tests/test_log_buffer.py
git commit -m "feat(logs): capture redacted records with bounded handler"
```

---

### Task 4: подписки, backpressure, replay и SSE-кодирование

**Files:**
- Modify: `src/purl_resolver/log_buffer.py`
- Test: `tests/test_log_buffer.py`

**Interfaces:**
- Consumes: `LogBuffer`, `LogEntry`.
- Produces:
  - `parse_log_event_id(token: str | None) -> tuple[str, int] | None`
  - `format_log_event_id(session_id: str, seq: int) -> str`
  - `format_sse_event(event: str, data: dict[str, object], event_id: str | None = None) -> str`
  - `LogSubscription` dataclass: `queue: asyncio.Queue[LogEntry]`, `backlog: list[LogEntry]`, `gap_reason: str | None`, `dropped: int`, `last_seq: int`, `closed: bool`.
  - `LogBuffer.subscribe(after: str | None = None, initial: int = 200) -> LogSubscription`
  - `LogBuffer.unsubscribe(subscription: LogSubscription) -> None`
  - `SUBSCRIBER_QUEUE_SIZE = 500`

- [ ] **Step 1: Написать падающие тесты**

Добавить в `tests/test_log_buffer.py`:

```python
import asyncio
import threading

import pytest

from purl_resolver.log_buffer import (
    LogBuffer,
    format_log_event_id,
    format_sse_event,
    parse_log_event_id,
)


def test_parse_and_format_event_id() -> None:
    token = format_log_event_id("abc", 42)
    assert token == "abc:42"
    assert parse_log_event_id(token) == ("abc", 42)
    assert parse_log_event_id(None) is None
    assert parse_log_event_id("broken") is None


def test_format_sse_event_is_single_data_line() -> None:
    out = format_sse_event("log", {"message": "a\nb"}, "s:1")
    assert out.startswith("id: s:1\nevent: log\ndata: ")
    assert out.endswith("\n\n")
    assert out.count("data: ") == 1


@pytest.mark.asyncio
async def test_subscribe_returns_backlog_and_live() -> None:
    buffer = LogBuffer()
    buffer.append(_record("old"))
    sub = buffer.subscribe(None, initial=10)
    try:
        assert [e.message for e in sub.backlog] == ["old"]
        buffer.append(_record("new"))
        await asyncio.sleep(0)
        assert (await asyncio.wait_for(sub.queue.get(), 1)).message == "new"
    finally:
        buffer.unsubscribe(sub)


@pytest.mark.asyncio
async def test_subscribe_gap_boundaries() -> None:
    buffer = LogBuffer(maxlen=3)
    for i in range(5):
        buffer.append(_record(f"m{i}"))
    contiguous = buffer.subscribe(format_log_event_id(buffer.session_id, 2), initial=0)
    assert contiguous.gap_reason is None
    assert [e.seq for e in contiguous.backlog] == [3, 4, 5]
    buffer.unsubscribe(contiguous)

    gap = buffer.subscribe(format_log_event_id(buffer.session_id, 1), initial=0)
    assert gap.gap_reason == "buffer_overflow"
    assert [e.seq for e in gap.backlog] == [3, 4, 5]
    buffer.unsubscribe(gap)


@pytest.mark.asyncio
async def test_foreign_session_token_forces_reset() -> None:
    buffer = LogBuffer()
    buffer.append(_record("x"))
    sub = buffer.subscribe(format_log_event_id("other", 1), initial=0)
    try:
        assert sub.gap_reason == "new_session"
        assert [e.message for e in sub.backlog] == ["x"]
    finally:
        buffer.unsubscribe(sub)


@pytest.mark.asyncio
async def test_subscribe_slow_consumer_drops_oldest() -> None:
    buffer = LogBuffer()
    sub = buffer.subscribe(None, initial=0)
    try:
        for i in range(510):
            buffer.append(_record(f"m{i}"))
        await asyncio.sleep(0.05)
        assert sub.queue.qsize() == 500
        assert sub.dropped >= 10
    finally:
        buffer.unsubscribe(sub)


def test_append_from_thread_publishes() -> None:
    async def scenario() -> None:
        buffer = LogBuffer()
        sub = buffer.subscribe(None, initial=0)
        try:
            thread = threading.Thread(target=buffer.append, args=(_record("threaded"),))
            thread.start()
            thread.join()
            assert (await asyncio.wait_for(sub.queue.get(), 1)).message == "threaded"
        finally:
            buffer.unsubscribe(sub)

    asyncio.run(scenario())
```

- [ ] **Step 2: Прогнать, убедиться что падает**

Run: `.venv/bin/python -m pytest tests/test_log_buffer.py -q`
Expected: FAIL — `ImportError` на новые имена.

- [ ] **Step 3: Реализовать подписки и кодирование**

Добавить в `log_buffer.py` импорты `asyncio`, `json`, `Callable` (если нужно) и
код:

```python
SUBSCRIBER_QUEUE_SIZE = 500


@dataclass
class LogSubscription:
    queue: asyncio.Queue[LogEntry]
    backlog: list[LogEntry]
    gap_reason: str | None
    last_seq: int
    dropped: int = 0
    closed: bool = False


def format_log_event_id(session_id: str, seq: int) -> str:
    return f"{session_id}:{seq}"


def parse_log_event_id(token: str | None) -> tuple[str, int] | None:
    if not token or ":" not in token:
        return None
    session_id, raw_seq = token.rsplit(":", 1)
    if not session_id:
        return None
    try:
        seq = int(raw_seq)
    except ValueError:
        return None
    return (session_id, seq) if seq >= 0 else None


def format_sse_event(
    event: str, data: dict[str, object], event_id: str | None = None
) -> str:
    lines = []
    if event_id is not None:
        lines.append(f"id: {event_id}")
    lines.append(f"event: {event}")
    payload = json.dumps(data, ensure_ascii=False, separators=(",", ":"))
    lines.append(f"data: {payload}")
    return "\n".join(lines) + "\n\n"
```

В `LogBuffer.__init__` добавить:
`self._subscribers: set[LogSubscription] = set()`,
`self._loop: asyncio.AbstractEventLoop | None = None`.

`subscribe`:

```python
def subscribe(
    self, after: str | None = None, initial: int = 200
) -> LogSubscription:
    parsed = parse_log_event_id(after)
    with self._lock:
        entries = list(self._entries)
        if parsed is not None and parsed[0] != self.session_id:
            gap_reason = "new_session"
            backlog = entries
        elif parsed is None:
            gap_reason = None
            backlog = entries[-initial:] if initial > 0 else []
        else:
            after_seq = parsed[1]
            if not entries:
                gap_reason = None
                backlog = []
            elif after_seq < entries[0].seq - 1:
                gap_reason = "buffer_overflow"
                backlog = entries
            else:
                gap_reason = None
                backlog = [e for e in entries if e.seq > after_seq]
        if backlog:
            last_seq = backlog[-1].seq
        elif entries:
            last_seq = entries[-1].seq
        else:
            last_seq = 0
        subscription = LogSubscription(
            queue=asyncio.Queue(maxsize=SUBSCRIBER_QUEUE_SIZE),
            backlog=backlog,
            gap_reason=gap_reason,
            last_seq=last_seq,
        )
        self._subscribers.add(subscription)
        self._loop = asyncio.get_running_loop()
    return subscription
```

`unsubscribe`:

```python
def unsubscribe(self, subscription: LogSubscription) -> None:
    subscription.closed = True
    with self._lock:
        self._subscribers.discard(subscription)
```

`append` после вставки записи (внутри lock) собирает `subs` и `loop`, затем вне
lock:

```python
if loop is not None and not loop.is_closed():
    for sub in subs:
        try:
            loop.call_soon_threadsafe(self._fanout, sub, entry)
        except RuntimeError:
            continue
```

`_fanout`:

```python
def _fanout(self, sub: LogSubscription, entry: LogEntry) -> None:
    if sub.closed or entry.seq <= sub.last_seq:
        return
    while True:
        try:
            sub.queue.put_nowait(entry)
            break
        except asyncio.QueueFull:
            try:
                sub.queue.get_nowait()
            except asyncio.QueueEmpty:
                pass
            sub.dropped += 1
    sub.last_seq = entry.seq
```

- [ ] **Step 4: Прогнать тесты**

Run: `.venv/bin/python -m pytest tests/test_log_buffer.py -q`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add src/purl_resolver/log_buffer.py tests/test_log_buffer.py
git commit -m "feat(logs): add bounded subscriptions and SSE encoding"
```

---

### Task 5: маршруты `/api/v1/logs/history` и `/api/v1/logs/stream`

**Files:**
- Create: `src/purl_resolver/routes/logs.py`
- Modify: `src/purl_resolver/router.py`
- Test: `tests/test_routes_logs.py`

**Interfaces:**
- Consumes: `LogBuffer`, `LogSubscription`, `format_sse_event`, `format_log_event_id`, `HEARTBEAT_SECONDS`.
- Produces:
  - `router` (APIRouter) с `history` и `stream`;
  - `get_log_history(...)`, `stream_logs(...)`, `_log_event_stream(buffer, token, initial, heartbeat=15.0)`.
  - `HEARTBEAT_SECONDS = 15.0`.

- [ ] **Step 1: Написать падающие тесты**

Создать `tests/test_routes_logs.py`:

```python
from __future__ import annotations

import asyncio
import json
import logging

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from starlette.requests import Request

from purl_resolver.log_buffer import LogBuffer
from purl_resolver.routes.logs import _log_event_stream, router


def _record(msg: str, level: int = logging.INFO, name: str = "purl_resolver.service"):
    return logging.LogRecord(name, level, __file__, 1, msg, (), None)


def _client(buffer: LogBuffer) -> TestClient:
    app = FastAPI()
    app.state.log_buffer = buffer
    app.include_router(router)
    return TestClient(app)


def test_history_returns_entries_and_meta() -> None:
    buffer = LogBuffer()
    buffer.append(_record("one"))
    buffer.append(_record("two", logging.WARNING))
    response = _client(buffer).get("/api/v1/logs/history")
    assert response.status_code == 200
    data = response.json()
    assert [e["message"] for e in data["entries"]] == ["one", "two"]
    assert data["latest_seq"] == 2
    assert data["session_id"] == buffer.session_id


def test_history_filters_and_limit() -> None:
    buffer = LogBuffer()
    buffer.append(_record("debug", logging.DEBUG))
    buffer.append(_record("info", logging.INFO, "purl_resolver.resolver.llm"))
    buffer.append(_record("error", logging.ERROR))
    data = _client(buffer).get(
        "/api/v1/logs/history",
        params={"level": "WARNING", "logger": "service", "limit": 1},
    ).json()
    assert [e["message"] for e in data["entries"]] == ["error"]


def test_history_invalid_level_is_422() -> None:
    response = _client(LogBuffer()).get(
        "/api/v1/logs/history", params={"level": "TRACE"}
    )
    assert response.status_code == 422


def test_history_unavailable_without_buffer() -> None:
    app = FastAPI()
    app.include_router(router)
    response = TestClient(app).get("/api/v1/logs/history")
    assert response.status_code == 503
    assert response.json() == {"error": "logs_unavailable"}


@pytest.mark.asyncio
async def test_stream_hello_backlog_and_live() -> None:
    buffer = LogBuffer()
    buffer.append(_record("old"))
    gen = _log_event_stream(buffer, None, 10)
    hello = await anext(gen)
    assert "event: hello" in hello
    first = await anext(gen)
    assert "event: log" in first
    assert "old" in first
    buffer.append(_record("live"))
    live = await asyncio.wait_for(anext(gen), 1)
    assert "live" in live
    await gen.aclose()


@pytest.mark.asyncio
async def test_stream_foreign_token_resets() -> None:
    buffer = LogBuffer()
    buffer.append(_record("x"))
    gen = _log_event_stream(buffer, "other:1", 0)
    assert "event: hello" in await anext(gen)
    reset = await anext(gen)
    assert "event: reset" in reset
    assert "new_session" in reset
    await gen.aclose()


@pytest.mark.asyncio
async def test_stream_heartbeat(monkeypatch) -> None:
    buffer = LogBuffer()
    gen = _log_event_stream(buffer, None, 0, heartbeat=0.01)
    assert "event: hello" in await anext(gen)
    beat = await asyncio.wait_for(anext(gen), 1)
    assert beat == ": keep-alive\n\n"
    await gen.aclose()


def test_stream_response_is_event_stream() -> None:
    app = FastAPI()
    app.state.log_buffer = LogBuffer()
    app.include_router(router)
    scope = {
        "type": "http",
        "method": "GET",
        "path": "/api/v1/logs/stream",
        "headers": [],
        "query_string": b"initial=0",
        "app": app,
    }
    request = Request(scope, receive=lambda: None)
    from purl_resolver.routes.logs import stream_logs

    response = asyncio.run(stream_logs(request, initial=0, after=None))
    assert response.media_type == "text/event-stream"
    assert response.headers["cache-control"] == "no-cache"
```

- [ ] **Step 2: Прогнать, убедиться что падает**

Run: `.venv/bin/python -m pytest tests/test_routes_logs.py -q`
Expected: FAIL — `ModuleNotFoundError: No module named 'purl_resolver.routes.logs'`.

- [ ] **Step 3: Реализовать маршруты**

Создать `src/purl_resolver/routes/logs.py`:

```python
from __future__ import annotations

import asyncio
import logging

from fastapi import APIRouter, Query, Request
from fastapi.responses import JSONResponse, StreamingResponse

from ..log_buffer import (
    LogBuffer,
    format_log_event_id,
    format_sse_event,
)

router = APIRouter()
HEARTBEAT_SECONDS = 15.0
_LEVEL_PATTERN = "^(DEBUG|INFO|WARNING|ERROR|CRITICAL)$"


def _buffer(request: Request) -> LogBuffer | None:
    return getattr(request.app.state, "log_buffer", None)


@router.get("/api/v1/logs/history")
async def get_log_history(
    request: Request,
    limit: int = Query(200, ge=1, le=2000),
    level: str | None = Query(None, pattern=_LEVEL_PATTERN),
    logger: str | None = None,
    job_id: str | None = None,
    q: str | None = None,
) -> JSONResponse:
    buffer = _buffer(request)
    if buffer is None:
        return JSONResponse(status_code=503, content={"error": "logs_unavailable"})
    entries = buffer.history(
        limit=limit, level=level, logger=logger, job_id=job_id, q=q
    )
    return JSONResponse(content={
        **buffer.snapshot_meta(),
        "entries": [entry.to_dict() for entry in entries],
    })


async def _log_event_stream(
    buffer: LogBuffer,
    token: str | None,
    initial: int,
    heartbeat: float = HEARTBEAT_SECONDS,
):
    subscription = buffer.subscribe(token, initial)
    try:
        yield format_sse_event("hello", buffer.snapshot_meta())
        if subscription.gap_reason:
            yield format_sse_event(
                "reset", {"reason": subscription.gap_reason, **buffer.snapshot_meta()}
            )
        for entry in subscription.backlog:
            yield format_sse_event(
                "log",
                entry.to_dict(),
                format_log_event_id(buffer.session_id, entry.seq),
            )
        while True:
            if subscription.dropped:
                count = subscription.dropped
                subscription.dropped = 0
                yield format_sse_event("dropped", {"count": count})
            try:
                entry = await asyncio.wait_for(
                    subscription.queue.get(), timeout=heartbeat
                )
            except asyncio.TimeoutError:
                yield ": keep-alive\n\n"
                continue
            yield format_sse_event(
                "log",
                entry.to_dict(),
                format_log_event_id(buffer.session_id, entry.seq),
            )
    finally:
        buffer.unsubscribe(subscription)


@router.get("/api/v1/logs/stream")
async def stream_logs(
    request: Request,
    initial: int = Query(200, ge=0, le=2000),
    after: str | None = None,
) -> StreamingResponse | JSONResponse:
    buffer = _buffer(request)
    if buffer is None:
        return JSONResponse(status_code=503, content={"error": "logs_unavailable"})
    token = request.headers.get("last-event-id") or after
    return StreamingResponse(
        _log_event_stream(buffer, token, initial),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",
        },
    )
```

В `router.py` добавить импорт `from .routes.logs import router as logs_router` и
`router.include_router(logs_router)`.

- [ ] **Step 4: Прогнать тесты**

Run: `.venv/bin/python -m pytest tests/test_routes_logs.py -q`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add src/purl_resolver/routes/logs.py src/purl_resolver/router.py tests/test_routes_logs.py
git commit -m "feat(logs): add history and SSE stream endpoints"
```

---

### Task 6: подключение capture-handler'а в `lifespan`

**Files:**
- Modify: `src/purl_resolver/main.py`
- Test: `tests/test_main.py`

**Interfaces:**
- Consumes: `LogBuffer`, `install_capture_handler`, `remove_capture_handler`.
- Produces: `app.state.log_buffer`, `app.state.log_capture_handler`; capture активен на время жизни приложения.

- [ ] **Step 1: Написать падающий тест**

Добавить в `tests/test_main.py`:

```python
def test_app_registers_logs_routes() -> None:
    from purl_resolver.main import app

    paths = {getattr(route, "path", "") for route in app.routes}
    assert "/api/v1/logs/history" in paths
    assert "/api/v1/logs/stream" in paths
```

- [ ] **Step 2: Прогнать, убедиться что падает**

Run: `.venv/bin/python -m pytest tests/test_main.py::test_app_registers_logs_routes -q`
Expected: FAIL — путей нет.

- [ ] **Step 3: Подключить буфер в `main.py`**

- Добавить импорт:
  `from .log_buffer import LogBuffer, install_capture_handler, remove_capture_handler`.
- В начале `lifespan`, **после** `configure_logging(app_settings.log_level_as_int())`:

```python
app.state.log_buffer = LogBuffer()
app.state.log_capture_handler = install_capture_handler(app.state.log_buffer)
```

- В `finally` перед закрытием pool:

```python
remove_capture_handler(app.state.log_capture_handler)
```

Capture ставится после загрузки настроек и `configure_logging`, чтобы ранние
строки старта уже шли через общий формат, а буфер существовал до подключения к
БД. `configure_logging` при смене уровня не удаляет capture.

- [ ] **Step 4: Прогнать тесты**

Run: `.venv/bin/python -m pytest tests/test_main.py tests/test_log_buffer.py tests/test_routes_logs.py -q`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add src/purl_resolver/main.py tests/test_main.py
git commit -m "feat(logs): install in-process capture during lifespan"
```

---

### Task 7: frontend-типы и API-клиент логов

**Files:**
- Modify: `frontend/src/types/api.ts`
- Create: `frontend/src/api/logs.ts`
- Test: `frontend/src/api/logs.test.ts`

**Interfaces:**
- Produces:
  - `LogLevel = 'DEBUG' | 'INFO' | 'WARNING' | 'ERROR' | 'CRITICAL'`
  - `LogEntry`, `LogHistoryResponse`, `LogStreamHello`, `LogResetEvent`
  - `fetchLogHistory(params?: LogHistoryParams): Promise<LogHistoryResponse>`
  - `openLogStream(options: LogStreamOptions): LogStreamHandle`
  - `LogStreamStatus = 'connecting' | 'live' | 'reconnecting' | 'closed'`

- [ ] **Step 1: Написать падающий тест**

Создать `frontend/src/api/logs.test.ts`:

```ts
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

const apiFetchMock = vi.fn()
vi.mock('./client', () => ({ apiFetch: (...args: unknown[]) => apiFetchMock(...args) }))

import { fetchLogHistory, openLogStream } from './logs'

class FakeEventSource {
  static CLOSED = 2
  static instances: FakeEventSource[] = []
  url: string
  readyState = 0
  onopen: ((event: Event) => void) | null = null
  onerror: ((event: Event) => void) | null = null
  listeners: Record<string, (event: MessageEvent) => void> = {}
  close = vi.fn()
  constructor(url: string) {
    this.url = url
    FakeEventSource.instances.push(this)
  }
  addEventListener(type: string, listener: (event: MessageEvent) => void) {
    this.listeners[type] = listener
  }
  emit(type: string, data: unknown) {
    this.listeners[type]?.({ data: JSON.stringify(data) } as MessageEvent)
  }
}

describe('logs api', () => {
  beforeEach(() => {
    vi.stubGlobal('EventSource', FakeEventSource)
    FakeEventSource.instances = []
    apiFetchMock.mockReset()
  })
  afterEach(() => {
    vi.unstubAllGlobals()
  })

  it('fetches history with filters', async () => {
    apiFetchMock.mockResolvedValue({ entries: [] })
    await fetchLogHistory({ limit: 5, level: 'WARNING', logger: 'service', job_id: 'j1', q: 'x' })
    expect(apiFetchMock.mock.calls[0][0]).toContain('/api/v1/logs/history?')
    const url = apiFetchMock.mock.calls[0][0] as string
    expect(url).toContain('limit=5')
    expect(url).toContain('level=WARNING')
    expect(url).toContain('logger=service')
    expect(url).toContain('job_id=j1')
    expect(url).toContain('q=x')
  })

  it('opens stream and dispatches events', () => {
    const onEntry = vi.fn()
    const onHello = vi.fn()
    const onReset = vi.fn()
    const onDropped = vi.fn()
    const onStatus = vi.fn()
    const handle = openLogStream({
      initial: 10,
      handlers: { onEntry, onHello, onReset, onDropped, onStatus },
    })
    const source = FakeEventSource.instances[0]
    expect(source.url).toBe('/api/v1/logs/stream?initial=10')
    source.emit('hello', { session_id: 's', pid: 1 })
    source.emit('log', { seq: 1 })
    source.emit('reset', { reason: 'new_session' })
    source.emit('dropped', { count: 2 })
    expect(onHello).toHaveBeenCalledWith({ session_id: 's', pid: 1 })
    expect(onEntry).toHaveBeenCalledWith({ seq: 1 })
    expect(onReset).toHaveBeenCalledWith({ reason: 'new_session' })
    expect(onDropped).toHaveBeenCalledWith({ count: 2 })
    source.open()
    expect(onStatus).toHaveBeenCalledWith('live')
    source.readyState = 0
    source.onerror?.(new Event('error'))
    expect(onStatus).toHaveBeenCalledWith('reconnecting')
    handle.close()
    expect(source.close).toHaveBeenCalled()
  })
})
```

- [ ] **Step 2: Прогнать, убедиться что падает**

Run: `npm --prefix frontend run test -- src/api/logs.test.ts`
Expected: FAIL — модуль `./logs` не найден.

- [ ] **Step 3: Добавить типы и реализовать клиент**

В `frontend/src/types/api.ts` добавить:

```ts
export type LogLevel = 'DEBUG' | 'INFO' | 'WARNING' | 'ERROR' | 'CRITICAL'

export interface LogEntry {
  seq: number
  timestamp: string
  level: LogLevel
  logger: string
  job_id: string | null
  message: string
  exc_text: string | null
  pid: number
}

export interface LogStreamHello {
  session_id: string
  pid: number
  started_at: string
  buffer_size: number
  oldest_seq: number | null
  latest_seq: number | null
}

export interface LogResetEvent extends LogStreamHello {
  reason: 'buffer_overflow' | 'new_session'
}

export interface LogHistoryResponse extends LogStreamHello {
  entries: LogEntry[]
}
```

Создать `frontend/src/api/logs.ts`:

```ts
import { apiFetch } from './client'
import type {
  LogEntry,
  LogHistoryResponse,
  LogLevel,
  LogResetEvent,
  LogStreamHello,
} from '../types/api'

export type LogStreamStatus = 'connecting' | 'live' | 'reconnecting' | 'closed'

export interface LogHistoryParams {
  limit?: number
  level?: LogLevel
  logger?: string
  job_id?: string
  q?: string
}

export function fetchLogHistory(
  params: LogHistoryParams = {},
): Promise<LogHistoryResponse> {
  const search = new URLSearchParams()
  for (const [key, value] of Object.entries(params)) {
    if (value !== undefined && value !== null && value !== '') {
      search.set(key, String(value))
    }
  }
  const query = search.toString()
  return apiFetch<LogHistoryResponse>(
    `/api/v1/logs/history${query ? `?${query}` : ''}`,
  )
}

export interface LogStreamHandlers {
  onHello?: (hello: LogStreamHello) => void
  onEntry?: (entry: LogEntry) => void
  onReset?: (event: LogResetEvent) => void
  onDropped?: (event: { count: number }) => void
  onStatus?: (status: LogStreamStatus) => void
}

export interface LogStreamOptions {
  initial?: number
  after?: string | null
  handlers: LogStreamHandlers
}

export interface LogStreamHandle {
  source: EventSource
  close: () => void
}

function parseJson<T>(event: MessageEvent): T | null {
  try {
    return JSON.parse(event.data) as T
  } catch {
    return null
  }
}

export function openLogStream(options: LogStreamOptions): LogStreamHandle {
  const search = new URLSearchParams({ initial: String(options.initial ?? 200) })
  if (options.after) search.set('after', options.after)
  const source = new EventSource(`/api/v1/logs/stream?${search.toString()}`)
  options.handlers.onStatus?.('connecting')

  source.addEventListener('hello', (event) => {
    const data = parseJson<LogStreamHello>(event as MessageEvent)
    if (data) options.handlers.onHello?.(data)
  })
  source.addEventListener('log', (event) => {
    const data = parseJson<LogEntry>(event as MessageEvent)
    if (data) options.handlers.onEntry?.(data)
  })
  source.addEventListener('reset', (event) => {
    const data = parseJson<LogResetEvent>(event as MessageEvent)
    if (data) options.handlers.onReset?.(data)
  })
  source.addEventListener('dropped', (event) => {
    const data = parseJson<{ count: number }>(event as MessageEvent)
    if (data) options.handlers.onDropped?.(data)
  })
  source.onopen = () => options.handlers.onStatus?.('live')
  source.onerror = () => {
    options.handlers.onStatus?.(
      source.readyState === EventSource.CLOSED ? 'closed' : 'reconnecting',
    )
  }

  return {
    source,
    close: () => source.close(),
  }
}
```

- [ ] **Step 4: Прогнать тесты**

Run: `npm --prefix frontend run test -- src/api/logs.test.ts`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add frontend/src/types/api.ts frontend/src/api/logs.ts frontend/src/api/logs.test.ts
git commit -m "feat(logs): add typed log API and SSE client"
```

---

### Task 8: чистые фильтры, время и форматирование строки

**Files:**
- Create: `frontend/src/views/logsFilters.ts`
- Test: `frontend/src/views/logsFilters.test.ts`

**Interfaces:**
- Consumes: `LogEntry`, `LogLevel`.
- Produces:
  - `LOG_LEVELS: readonly LogLevel[]`
  - `LEVEL_RANK: Record<LogLevel, number>`
  - `LogFilters` с `minLevel`, `logger`, `jobId`, `query`
  - `matchesLogFilters(entry: LogEntry, filters: LogFilters): boolean`
  - `formatLogTime(iso: string, timezone: 'utc' | 'local'): string`
  - `formatLogLine(entry: LogEntry, timezone: 'utc' | 'local'): string`

- [ ] **Step 1: Написать падающие тесты**

Создать `frontend/src/views/logsFilters.test.ts`:

```ts
import { describe, expect, it } from 'vitest'
import type { LogEntry } from '../types/api'
import {
  formatLogLine,
  formatLogTime,
  matchesLogFilters,
} from './logsFilters'

function entry(overrides: Partial<LogEntry> = {}): LogEntry {
  return {
    seq: 1,
    timestamp: '2026-11-30T09:57:32.123Z',
    level: 'INFO',
    logger: 'service',
    job_id: null,
    message: 'hello',
    exc_text: null,
    pid: 1,
    ...overrides,
  }
}

describe('logsFilters', () => {
  it('minimum level includes higher severities and excludes lower', () => {
    const filters = { minLevel: 'INFO' as const, logger: null, jobId: '', query: '' }
    expect(matchesLogFilters(entry({ level: 'DEBUG' }), filters)).toBe(false)
    expect(matchesLogFilters(entry({ level: 'INFO' }), filters)).toBe(true)
    expect(matchesLogFilters(entry({ level: 'CRITICAL' }), filters)).toBe(true)
  })

  it('filters by logger exactly and job id by substring', () => {
    const filters = { minLevel: 'DEBUG' as const, logger: 'resolver.llm', jobId: 'AB', query: '' }
    expect(matchesLogFilters(entry({ logger: 'resolver.llm', job_id: 'xabx' }), filters)).toBe(true)
    expect(matchesLogFilters(entry({ logger: 'service', job_id: 'xabx' }), filters)).toBe(false)
  })

  it('searches message and exception text case-insensitively', () => {
    const filters = { minLevel: 'DEBUG' as const, logger: null, jobId: '', query: 'boom' }
    expect(matchesLogFilters(entry({ message: 'BOOM' }), filters)).toBe(true)
    expect(matchesLogFilters(entry({ exc_text: 'Traceback BOOM' }), filters)).toBe(true)
    expect(matchesLogFilters(entry({ message: 'quiet' }), filters)).toBe(false)
  })

  it('keeps UTC timestamps and formats copyable lines', () => {
    const item = entry({ job_id: 'j1', level: 'WARNING', exc_text: 'Traceback' })
    expect(formatLogTime(item.timestamp, 'utc')).toBe(item.timestamp)
    const line = formatLogLine(item, 'utc')
    expect(line).toContain(item.timestamp)
    expect(line).toContain('WARNING')
    expect(line).toContain('service')
    expect(line).toContain('[job=j1]')
    expect(line).toContain('Traceback')
  })
})
```

- [ ] **Step 2: Прогнать, убедиться что падает**

Run: `npm --prefix frontend run test -- src/views/logsFilters.test.ts`
Expected: FAIL — модуль `./logsFilters` не найден.

- [ ] **Step 3: Реализовать чистые функции**

Создать `frontend/src/views/logsFilters.ts`:

```ts
import type { LogEntry, LogLevel } from '../types/api'

export const LOG_LEVELS: readonly LogLevel[] = [
  'DEBUG', 'INFO', 'WARNING', 'ERROR', 'CRITICAL',
]

export const LEVEL_RANK: Record<LogLevel, number> = {
  DEBUG: 10,
  INFO: 20,
  WARNING: 30,
  ERROR: 40,
  CRITICAL: 50,
}

export interface LogFilters {
  minLevel: LogLevel
  logger: string | null
  jobId: string
  query: string
}

export function matchesLogFilters(entry: LogEntry, filters: LogFilters): boolean {
  if (LEVEL_RANK[entry.level] < LEVEL_RANK[filters.minLevel]) return false
  if (filters.logger && entry.logger !== filters.logger) return false
  const jobId = filters.jobId.trim().toLocaleLowerCase()
  if (jobId && !(entry.job_id ?? '').toLocaleLowerCase().includes(jobId)) return false
  const query = filters.query.trim().toLocaleLowerCase()
  if (query) {
    const haystack = `${entry.message}\n${entry.exc_text ?? ''}`.toLocaleLowerCase()
    if (!haystack.includes(query)) return false
  }
  return true
}

function pad(value: number, size = 2): string {
  return String(value).padStart(size, '0')
}

export function formatLogTime(iso: string, timezone: 'utc' | 'local'): string {
  if (timezone === 'utc') return iso
  const date = new Date(iso)
  return [
    `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())}`,
    `${pad(date.getHours())}:${pad(date.getMinutes())}:${pad(date.getSeconds())}.${pad(date.getMilliseconds(), 3)}`,
  ].join(' ')
}

export function formatLogLine(entry: LogEntry, timezone: 'utc' | 'local'): string {
  const job = entry.job_id ? ` [job=${entry.job_id}]` : ''
  const line = `${formatLogTime(entry.timestamp, timezone)}  ${entry.level.padEnd(8)}  ${entry.logger}${job}  ${entry.message}`
  return entry.exc_text ? `${line}\n${entry.exc_text}` : line
}
```

- [ ] **Step 4: Прогнать тесты**

Run: `npm --prefix frontend run test -- src/views/logsFilters.test.ts`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add frontend/src/views/logsFilters.ts frontend/src/views/logsFilters.test.ts
git commit -m "feat(logs): add client log filters and formatting"
```

---

### Task 9: страница `/logs`, навигация, i18n и тесты

**Files:**
- Create: `frontend/src/views/Logs.vue`
- Create: `frontend/src/views/Logs.test.ts`
- Modify: `frontend/src/router/index.ts`
- Modify: `frontend/src/components/AppNav.vue`
- Modify: `frontend/src/views/HomePage.vue`
- Modify: `frontend/src/i18n/locales/en.json`
- Modify: `frontend/src/i18n/locales/ru.json`

**Interfaces:**
- Consumes: `openLogStream`, `fetchLogHistory` (только если понадобится), `matchesLogFilters`, `LOG_LEVELS`, `formatLogLine`, `formatLogTime`, `getSettings`.
- Produces: route `logs`, nav item `nav.logs`, tile `logs.title/subtitle`, полный набор ключей `logs.*`.

- [ ] **Step 1: Написать падающий тест страницы**

Создать `frontend/src/views/Logs.test.ts`:

```ts
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises } from '@vue/test-utils'
import { mountWithI18n } from '../tests/i18n'

const streamHandlers: { current: any } = { current: null }
const closeMock = vi.fn()
const openLogStreamMock = vi.fn((options: any) => {
  streamHandlers.current = options.handlers
  return { source: {}, close: closeMock }
})
const getSettingsMock = vi.fn()

vi.mock('../api/logs', () => ({
  openLogStream: (options: unknown) => openLogStreamMock(options),
  fetchLogHistory: vi.fn(),
}))
vi.mock('../api/settings', () => ({
  getSettings: () => getSettingsMock(),
}))

import Logs from './Logs.vue'

function logEntry(overrides: Record<string, unknown> = {}) {
  return {
    seq: 1,
    timestamp: '2026-11-30T09:57:32.123Z',
    level: 'INFO',
    logger: 'service',
    job_id: null,
    message: 'hello',
    exc_text: null,
    pid: 1,
    ...overrides,
  }
}

function emitEntry(overrides: Record<string, unknown> = {}) {
  streamHandlers.current.onEntry(logEntry(overrides))
}

async function mountLogs() {
  const wrapper = mountWithI18n(Logs, {
    global: { stubs: { RouterLink: true } },
  })
  await flushPromises()
  return wrapper
}

describe('Logs.vue', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    streamHandlers.current = null
    getSettingsMock.mockResolvedValue({ log_level: 'INFO' })
    Object.defineProperty(navigator, 'clipboard', {
      configurable: true,
      value: { writeText: vi.fn().mockResolvedValue(undefined) },
    })
    localStorage.clear()
  })

  it('opens the stream with initial backlog and renders entries', async () => {
    const wrapper = await mountLogs()
    expect(openLogStreamMock).toHaveBeenCalledWith(
      expect.objectContaining({ initial: 200 }),
    )
    streamHandlers.current.onHello({ session_id: 's1', pid: 1 })
    emitEntry({ message: 'first' })
    await flushPromises()
    expect(wrapper.findAll('[data-test="logs-entry"]')).toHaveLength(1)
    expect(wrapper.text()).toContain('first')
  })

  it('filters by minimum level, logger, job id and search', async () => {
    const wrapper = await mountLogs()
    streamHandlers.current.onHello({ session_id: 's1', pid: 1 })
    emitEntry({ seq: 1, level: 'INFO', logger: 'service', message: 'alpha' })
    emitEntry({ seq: 2, level: 'ERROR', logger: 'resolver.llm', message: 'beta', job_id: 'job-a' })
    emitEntry({ seq: 3, level: 'DEBUG', logger: 'service', message: 'gamma' })
    await flushPromises()
    expect(wrapper.findAll('[data-test="logs-entry"]')).toHaveLength(2)

    await wrapper.find('[data-test="logs-filter-level"]').setValue('ERROR')
    expect(wrapper.findAll('[data-test="logs-entry"]')).toHaveLength(1)
    expect(wrapper.text()).toContain('beta')

    await wrapper.find('[data-test="logs-filter-level"]').setValue('DEBUG')
    await wrapper.find('[data-test="logs-filter-logger"]').setValue('resolver.llm')
    expect(wrapper.findAll('[data-test="logs-entry"]')).toHaveLength(1)

    await wrapper.find('[data-test="logs-filter-logger"]').setValue('')
    await wrapper.find('[data-test="logs-filter-job"]').setValue('job-')
    expect(wrapper.findAll('[data-test="logs-entry"]')).toHaveLength(1)

    await wrapper.find('[data-test="logs-filter-job"]').setValue('')
    await wrapper.find('[data-test="logs-filter-search"]').setValue('ALPHA')
    expect(wrapper.findAll('[data-test="logs-entry"]')).toHaveLength(1)
    expect(wrapper.text()).toContain('alpha')
  })

  it('pauses the view without dropping incoming entries', async () => {
    const wrapper = await mountLogs()
    streamHandlers.current.onHello({ session_id: 's1', pid: 1 })
    emitEntry({ seq: 1, message: 'one' })
    await flushPromises()
    await wrapper.find('[data-test="logs-pause"]').trigger('click')
    emitEntry({ seq: 2, message: 'two' })
    await flushPromises()
    expect(wrapper.findAll('[data-test="logs-entry"]')).toHaveLength(1)
    expect(wrapper.text()).toContain('1')
    await wrapper.find('[data-test="logs-resume"]').trigger('click')
    expect(wrapper.findAll('[data-test="logs-entry"]')).toHaveLength(2)
    expect(wrapper.text()).toContain('two')
  })

  it('clears the view and copies visible lines', async () => {
    const wrapper = await mountLogs()
    streamHandlers.current.onHello({ session_id: 's1', pid: 1 })
    emitEntry({ message: 'copy me' })
    await flushPromises()
    await wrapper.find('[data-test="logs-copy"]').trigger('click')
    expect(navigator.clipboard.writeText).toHaveBeenCalledWith(
      expect.stringContaining('copy me'),
    )
    await wrapper.find('[data-test="logs-clear"]').trigger('click')
    expect(wrapper.findAll('[data-test="logs-entry"]')).toHaveLength(0)
  })

  it('shows reset, dropped, connection and trace states', async () => {
    const wrapper = await mountLogs()
    streamHandlers.current.onHello({ session_id: 's1', pid: 1 })
    streamHandlers.current.onReset({ reason: 'new_session', session_id: 's1' })
    streamHandlers.current.onDropped({ count: 3 })
    streamHandlers.current.onStatus('reconnecting')
    emitEntry({ message: 'failed', exc_text: 'Traceback boom' })
    await flushPromises()
    expect(wrapper.find('[data-test="logs-reset-banner"]').exists()).toBe(true)
    expect(wrapper.find('[data-test="logs-dropped-banner"]').text()).toContain('3')
    expect(wrapper.find('[data-test="logs-status"]').text()).toContain('Reconnecting')
    await wrapper.find('[data-test="logs-trace-toggle"]').trigger('click')
    expect(wrapper.find('[data-test="logs-trace"]').text()).toContain('Traceback boom')
  })

  it('shows the capture level hint from settings', async () => {
    getSettingsMock.mockResolvedValue({ log_level: 'WARNING' })
    const wrapper = await mountLogs()
    expect(wrapper.find('[data-test="logs-hint-level"]').text()).toContain('WARNING')
  })
})
```

- [ ] **Step 2: Прогнать, убедиться что падает**

Run: `npm --prefix frontend run test -- src/views/Logs.test.ts`
Expected: FAIL — `Failed to resolve import "./Logs.vue"`.

- [ ] **Step 3: Добавить маршрут, навигацию, плитку и i18n**

- `frontend/src/router/index.ts`: маршрут

```ts
{
  path: '/logs',
  name: 'logs',
  component: () => import('../views/Logs.vue'),
},
```

- `frontend/src/components/AppNav.vue`: **не** добавлять Logs в массив
  `routes` с бизнес-разделами. Сделать правую группу утилит рядом с
  «Настройками»:

```vue
<div class="nav-right">
  <router-link to="/logs" class="nav-link" active-class="nav-link--active">
    {{ t('nav.logs') }}
  </router-link>
  <router-link to="/settings" class="nav-link" active-class="nav-link--active">
    {{ t('nav.settings') }}
  </router-link>
</div>
```

  CSS: `.nav-right { margin-left: auto; display: flex; gap: 0.25rem; }`;
  у `.nav-link--settings` убрать `margin-left: auto` (его заменяет
  `.nav-right`). Визуальный порядок справа: «Логи», затем «Настройки».
- `frontend/src/views/HomePage.vue`: добавить `{ route: '/logs', ns: 'logs' }`
  последним, сразу после плитки настроек, чтобы утилита не вставала в ряд
  бизнес-функций.
- `en.json`:
  - в `nav`: `"logs": "Logs"`;
  - новый блок `logs` (ключи использовать в компоненте):
    `title`, `subtitle`, `status.connecting/live/reconnecting/closed`,
    `pause`, `resume`, `paused`, `autoscroll`, `autoscrollOff`,
    `timezone`, `utc`, `local`, `copy`, `copied`, `clear`, `empty`,
    `searchPlaceholder`, `jobIdPlaceholder`, `logger`, `allLoggers`, `level`,
    `levelAbove` (`"{level} and above"`), `levels.DEBUG/INFO/WARNING/ERROR/CRITICAL`,
    `newRecords` (`"New: {count}"`), `jumpToLatest`, `reset`,
    `dropped` (`"Dropped {count} events because the view could not keep up"`),
    `clientDropped` (`"Dropped {count} old lines from the view"`),
    `captureLevelHint` (`"Capture level: {level}. Change it in Settings to see more detail."`),
    `trace`, `loadError` (`"Failed to load logs: {message}"`),
    `historyNote` (`"History is kept only until the process restarts."`).
- `ru.json`: те же ключи с русскими формулировками.

- [ ] **Step 4: Реализовать `Logs.vue`**

Требования к поведению и разметке:

- `data-test` атрибуты: `logs-status`, `logs-filter-level`, `logs-filter-logger`,
  `logs-filter-job`, `logs-filter-search`, `logs-pause`, `logs-resume`,
  `logs-autoscroll`, `logs-timezone`, `logs-clear`, `logs-copy`, `logs-entry`,
  `logs-empty`, `logs-reset-banner`, `logs-dropped-banner`,
  `logs-client-dropped-banner`, `logs-new-count`, `logs-jump-bottom`,
  `logs-hint-level`, `logs-trace-toggle`, `logs-trace`.
- Состояние: `entries` (max 5000), `minLevel='INFO'`, `loggerFilter=''`,
  `jobFilter=''`, `search=''`, `paused=false`, `pausedAtSeq=0`,
  `autoScroll=true`, `timezone='utc'`, `status='connecting'`, `sessionId=null`,
  `lastSeq=0`, `resetBanner=false`, `droppedCount=0`, `clientDropped=0`,
  `settingsLevel='INFO'`, `expandedTraces = ref<Set<number>>(new Set())`.
- `onMounted`: `getSettings().then(s => settingsLevel = s.log_level).catch(() => {})`;
  `openStream()`; восстановить `timezone` из `localStorage`.
- `openStream`: `openLogStream({ initial: 200, handlers: { onHello, onEntry, onReset, onDropped, onStatus } })`;
  хранить handle в переменной и закрывать в `onBeforeUnmount`.
- `onHello`: если `sessionId` уже был и `hello.session_id` другой — очистить
  `entries`, `lastSeq=0`, `resetBanner=false`; затем `sessionId=hello.session_id`.
- `onEntry`: если `entry.seq <= lastSeq` — игнорировать; иначе `lastSeq=entry.seq`,
  `entries.push(entry)`; если длина > 5000 — удалить первые `length - 5000` и
  увеличить `clientDropped` на это число; если `autoScroll` — прокрутить вниз
  через `nextTick`.
- `onReset`: `entries=[]`, `lastSeq=0`, `resetBanner=true`.
- `onDropped`: `droppedCount += count`; показать
  `data-test="logs-dropped-banner"` с `t('logs.dropped', { count: droppedCount })`.
- `clientDropped > 0`: показать `data-test="logs-client-dropped-banner"` с
  `t('logs.clientDropped', { count: clientDropped })`.
- `onStatus`: `status = value`.
- `togglePause`: при паузе `paused=true`, `pausedAtSeq = lastSeq`; при
  возобновлении `paused=false`, `pausedAtSeq=0`, прокрутить вниз.
- `newCount`: число `entries` с `seq > pausedAtSeq`, когда `paused`.
- `visibleEntries`: `paused ? entries.filter(e => e.seq <= pausedAtSeq) : entries`,
  затем `.filter(e => matchesLogFilters(e, { minLevel, logger: loggerFilter || null, jobId: jobFilter, query: search }))`.
- `loggerOptions`: уникальные `logger` из `entries`, отсортированные, плюс
  текущий выбранный.
- `onScroll`: `autoScroll = distanceFromBottom < 40`.
- `toggleAutoScroll`: `autoScroll=true`, прокрутить вниз.
- `clearView`: `entries=[]`, `resetBanner=false`, `droppedCount=0`,
  `clientDropped=0` (lastSeq не сбрасывать, чтобы живые записи продолжали
  приниматься).
- `copyVisible`: `navigator.clipboard.writeText(visibleEntries.map(e => formatLogLine(e, timezone)).join('\n'))`;
  на 2 секунды показать `copied`.
- `timezone` переключатель: `localStorage.setItem('logsTimezone', value)`.
- `formatLogTime` использовать для отображения времени.
- Уровень: `<select data-test="logs-filter-level">` с `LOG_LEVELS`; подпись
  опции — `t('logs.levels.X')`; для минимального смысла заголовок
  `t('logs.level')` и подсказка `t('logs.levelAbove', { level: ... })` не
  обязательна, но выбранное значение должно быть понятно.
- `logs-hint-level`: показать, если `settingsLevel !== 'DEBUG'`, текст
  `t('logs.captureLevelHint', { level: settingsLevel })` + `<router-link to="/settings">`.
- Для `exc_text`: кнопка `logs-trace-toggle`, раскрывающая `<pre data-test="logs-trace">`.
- CSS: monospace-лента, цветовые классы `level-debug/info/warning/error/critical`,
  скроллируемый контейнер, sticky-панель; использовать существующие CSS-переменные.

- [ ] **Step 5: Прогнать тесты**

Run: `npm --prefix frontend run test -- src/views/Logs.test.ts src/api/logs.test.ts src/views/logsFilters.test.ts`
Expected: PASS.

- [ ] **Step 6: Commit**

```bash
git add frontend/src/views/Logs.vue frontend/src/views/Logs.test.ts \
  frontend/src/router/index.ts frontend/src/components/AppNav.vue \
  frontend/src/views/HomePage.vue frontend/src/i18n/locales/en.json \
  frontend/src/i18n/locales/ru.json
git commit -m "feat(logs): add live logs page with filters and controls"
```

---

### Task 10: спецификации и README

**Files:**
- Modify: `specs/contracts/api-contract.md`
- Modify: `specs/architecture/layers.md`
- Modify: `specs/domains/web-ui.md`
- Modify: `specs/INDEX.md`
- Modify: `README.md`

**Interfaces:**
- Consumes: итоговое поведение Task 1–9.
- Produces: актуальные контракт, архитектурная спека, UI-спека, индекс и пользовательская документация.

- [ ] **Step 1: Обновить API-контракт**

Добавить разделы `GET /api/v1/logs/history` и `GET /api/v1/logs/stream`:

- history: query `limit/level/logger/job_id/q`, response с `entries`,
  `session_id`, `pid`, `started_at`, `buffer_size`, `oldest_seq`, `latest_seq`;
  `level` — минимальный; `logger`/`job_id`/`q` — case-insensitive подстроки.
- stream: query `initial/after`, приоритет `Last-Event-ID`; формат событий
  `hello`, `log` (`id: <session_id>:<seq>`), `reset` (`buffer_overflow` /
  `new_session`), `dropped`, heartbeat; правила backlog, границы
  `after < oldest_seq - 1`, пустой буфер, токен чужой сессии.
- Отметить: in-process, один процесс uvicorn; после рестарта история пуста;
  авторизации нет; `db`/`searxng` не входят.
- В таблицу Error Handling добавить `logs_unavailable` (503), если буфер не
  инициализирован.

- [ ] **Step 2: Обновить архитектурную спеку**

В `specs/architecture/layers.md`:

- в схему API Layer добавить `/api/v1/logs/history` и `/api/v1/logs/stream`,
  `routes/logs.py`;
- в Import Rules: `routes/logs.py` читает `request.app.state.log_buffer`, не
  импортирует storage/resolver; `log_buffer.py` импортирует `logging_config`;
- в Layer Responsibilities добавить `Log Buffer` (`log_buffer.py`): capture
  handler, фильтры и порядок, буфер 2000, подписки/backpressure, SSE-кодирование;
- в Logging and Observability добавить раздел о web capture: capture-handler
  раньше stdout, `RedactingFilter` до сохранения, `exc_text` вместо raw
  `exc_info`, исключение `/api/v1/logs*` и `routes.logs`, single-process
  ограничение, отсутствие файловой истории (сессия C за рамками);
- в Web UI Layer добавить `Logs.vue`, `api/logs.ts`, `logsFilters.ts`.

- [ ] **Step 3: Обновить UI-спеку**

В `specs/domains/web-ui.md`:

- описание: теперь семь tool pages, включая Logs;
- Key Files: `Logs.vue`, `Logs.test.ts`, `api/logs.ts`, `logsFilters.ts`,
  `logsFilters.test.ts`; обновить счётчик маршрутов (8 page routes + catch-all);
- Flow: открытие `/logs`, SSE-поток, начальная выдача, фильтры, пауза, reset;
- Invariants: live-only, client-side filters, минимальный уровень, UTC/local,
  авторизации нет, single-process, отсутствие db/searxng;
- Test Coverage: добавить новые тесты;
- Global: nav включает Logs в правой группе утилит рядом с «Настройками» (не
  среди бизнес-разделов); home включает плитку Logs рядом с настройками;
  обновить перечисление ссылок.

- [ ] **Step 4: Обновить INDEX и README**

- `specs/INDEX.md`: задачу «View application logs in the web UI» сопоставить с
  `contracts/api-contract.md`, `architecture/layers.md`, `domains/web-ui.md`;
  в Directory Listing отразить `Logs.vue`/логирование.
- `README.md`, раздел «Viewing logs»: добавить подраздел о веб-разделе `/logs`:
  живой поток текущего запуска, фильтры/поиск/пауза/автоскролл/копирование,
  история до рестарта, SSE-переподключение, `log_level=DEBUG` для DEBUG,
  отсутствие `db`/`searxng` до сессии C, ограничение одного процесса.

- [ ] **Step 5: Commit**

```bash
git add specs README.md
git commit -m "docs: document web logs viewer and API"
```

---

### Task 11: финальная проверка

**Files:** нет новых.

- [ ] **Step 1: Полный backend-прогон**

Run: `SKIP_E2E=1 .venv/bin/python -m pytest -q`
Expected: PASS.

- [ ] **Step 2: Ruff**

Run: `.venv/bin/python -m ruff check src tests`
Expected: без новых замечаний.

- [ ] **Step 3: Frontend tests**

Run: `npm --prefix frontend run test`
Expected: PASS.

- [ ] **Step 4: Frontend build**

Run: `npm --prefix frontend run build`
Expected: успешная сборка без ошибок TypeScript.

- [ ] **Step 5: Проверить рабочее дерево**

Run: `git status --short`
Expected: пусто или только осознанные изменения; при остатках — закоммитить
отдельным сообщением `chore(logs): finalize web logs UI`.
