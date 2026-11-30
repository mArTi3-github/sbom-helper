from __future__ import annotations

import logging
import re
import sys

import pytest

from purl_resolver.log_buffer import (
    LogBuffer,
    LogCaptureFilter,
    LogCaptureHandler,
    install_capture_handler,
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
