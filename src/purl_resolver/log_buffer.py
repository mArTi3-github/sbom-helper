from __future__ import annotations

import logging
import os
import threading
from collections import deque
from dataclasses import dataclass
from datetime import datetime, timezone
from uuid import uuid4

from .logging_config import (
    NoiseFilter,
    RedactingFilter,
    access_request_target,
    current_job_id,
    redact_text,
)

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
