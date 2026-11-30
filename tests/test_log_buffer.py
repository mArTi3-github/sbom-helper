from __future__ import annotations

import asyncio
import logging
import re
import sys
import threading
from collections.abc import Callable

import pytest

from purl_resolver.log_buffer import (
    LogBuffer,
    LogCaptureFilter,
    LogCaptureHandler,
    format_log_event_id,
    format_sse_event,
    install_capture_handler,
    parse_log_event_id,
    remove_capture_handler,
)
from purl_resolver.logging_config import RedactingFilter, job_context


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


@pytest.fixture
def restore_root_handlers():
    root = logging.getLogger()
    handlers = list(root.handlers)
    level = root.level
    names = ("uvicorn", "uvicorn.error", "uvicorn.access", "httpx", "httpcore", "asyncio")
    saved = {
        n: (
            logging.getLogger(n).level,
            logging.getLogger(n).propagate,
            list(logging.getLogger(n).handlers),
        )
        for n in names
    }
    yield root
    root.handlers = handlers
    root.setLevel(level)
    for n, (lvl, propagate, hs) in saved.items():
        lg = logging.getLogger(n)
        lg.setLevel(lvl)
        lg.propagate = propagate
        lg.handlers = hs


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


def test_capture_filter_excludes_own_buffer_logger() -> None:
    f = LogCaptureFilter()
    own = logging.LogRecord(
        "purl_resolver.log_buffer", logging.INFO, __file__, 1, "x", (), None
    )
    assert f.filter(own) is False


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


def test_parse_and_format_event_id() -> None:
    token = format_log_event_id("abc", 42)
    assert token == "abc:42"
    assert parse_log_event_id(token) == ("abc", 42)
    assert parse_log_event_id(None) is None
    assert parse_log_event_id("broken") is None
    assert parse_log_event_id(":5") is None
    assert parse_log_event_id("abc:-1") is None
    assert parse_log_event_id("a:b:7") == ("a:b", 7)


def test_format_sse_event_is_single_data_line() -> None:
    out = format_sse_event("log", {"message": "a\nb"}, "s:1")
    assert out.startswith("id: s:1\nevent: log\ndata: ")
    assert out.endswith("\n\n")
    assert out.count("data: ") == 1


def test_format_sse_event_without_id() -> None:
    out = format_sse_event("snapshot", {"a": 1})
    assert out.startswith("event: snapshot\ndata: ")
    assert "id: " not in out


@pytest.mark.asyncio
async def test_malformed_token_uses_initial_backlog() -> None:
    buffer = LogBuffer()
    for i in range(5):
        buffer.append(_record(f"m{i}"))
    sub = buffer.subscribe("broken", initial=2)
    try:
        assert sub.gap_reason is None
        assert [e.message for e in sub.backlog] == ["m3", "m4"]
    finally:
        buffer.unsubscribe(sub)


@pytest.mark.asyncio
async def test_token_at_latest_yields_live_only() -> None:
    buffer = LogBuffer()
    for i in range(3):
        buffer.append(_record(f"m{i}"))
    sub = buffer.subscribe(format_log_event_id(buffer.session_id, 3), initial=10)
    try:
        assert sub.gap_reason is None
        assert sub.backlog == []
        buffer.append(_record("m3"))
        await asyncio.sleep(0)
        assert (await asyncio.wait_for(sub.queue.get(), 1)).message == "m3"
    finally:
        buffer.unsubscribe(sub)


@pytest.mark.asyncio
async def test_token_on_empty_buffer_yields_live_only() -> None:
    buffer = LogBuffer()
    sub = buffer.subscribe(format_log_event_id(buffer.session_id, 0), initial=10)
    try:
        assert sub.gap_reason is None
        assert sub.backlog == []
    finally:
        buffer.unsubscribe(sub)


@pytest.mark.asyncio
async def test_unsubscribe_stops_delivery() -> None:
    buffer = LogBuffer()
    sub = buffer.subscribe(None, initial=0)
    buffer.unsubscribe(sub)
    buffer.append(_record("after"))
    await asyncio.sleep(0)
    assert sub.closed is True
    assert sub.queue.empty()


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


@pytest.mark.asyncio
async def test_reversed_wakeup_scheduling_keeps_order(monkeypatch) -> None:
    buffer = LogBuffer()
    sub = buffer.subscribe(None, initial=0)
    assert buffer._loop is not None
    scheduled: list[tuple[Callable[..., None], tuple[object, ...]]] = []

    def collect(callback: Callable[..., None], *args: object) -> None:
        scheduled.append((callback, args))

    monkeypatch.setattr(buffer._loop, "call_soon_threadsafe", collect)
    try:
        buffer.append(_record("first"))
        buffer.append(_record("second"))
        assert len(scheduled) == 1
        for callback, args in reversed(scheduled):
            callback(*args)
        received = []
        while not sub.queue.empty():
            received.append(sub.queue.get_nowait())
        assert [e.seq for e in received] == [1, 2]
        assert [e.message for e in received] == ["first", "second"]
    finally:
        buffer.unsubscribe(sub)


@pytest.mark.asyncio
async def test_concurrent_thread_appends_keep_order() -> None:
    buffer = LogBuffer()
    sub = buffer.subscribe(None, initial=0)
    total = 200
    workers = 4

    def produce(offset: int) -> None:
        for i in range(offset, total, workers):
            buffer.append(_record(f"m{i}"))

    try:
        threads = [threading.Thread(target=produce, args=(n,)) for n in range(workers)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
        for _ in range(3):
            await asyncio.sleep(0)
        received = []
        while not sub.queue.empty():
            received.append(sub.queue.get_nowait())
        assert [e.seq for e in received] == list(range(1, total + 1))
        assert sub.dropped == 0
    finally:
        buffer.unsubscribe(sub)
