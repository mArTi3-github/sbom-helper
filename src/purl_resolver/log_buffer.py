from __future__ import annotations

import asyncio
import json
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
SUBSCRIBER_QUEUE_SIZE = 500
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


@dataclass(eq=False)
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


def format_sse_event(event: str, data: dict[str, object], event_id: str | None = None) -> str:
    lines = []
    if event_id is not None:
        lines.append(f"id: {event_id}")
    lines.append(f"event: {event}")
    payload = json.dumps(data, ensure_ascii=False, separators=(",", ":"))
    lines.append(f"data: {payload}")
    return "\n".join(lines) + "\n\n"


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
        self._subscribers: set[LogSubscription] = set()
        self._loop: asyncio.AbstractEventLoop | None = None
        self._pending: deque[LogEntry] = deque()
        self._drain_scheduled = False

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
            loop = self._loop
            schedule = False
            if (
                self._subscribers
                and loop is not None
                and not loop.is_closed()
                and loop.is_running()
            ):
                self._pending.append(entry)
                if not self._drain_scheduled:
                    self._drain_scheduled = True
                    schedule = True
            elif loop is not None and loop.is_closed():
                self._pending.clear()
                self._drain_scheduled = False
        if schedule and loop is not None:
            try:
                loop.call_soon_threadsafe(self._drain)
            except RuntimeError:
                with self._lock:
                    self._pending.clear()
                    self._drain_scheduled = False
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

    def subscribe(self, after: str | None = None, initial: int = 200) -> LogSubscription:
        parsed = parse_log_event_id(after)
        with self._lock:
            entries = list(self._entries)
            if parsed is not None and parsed[0] != self.session_id:
                gap_reason: str | None = "new_session"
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
            loop = asyncio.get_running_loop()
            if self._loop is not loop:
                self._pending.clear()
                self._drain_scheduled = False
            self._loop = loop
            self._subscribers.add(subscription)
        return subscription

    def unsubscribe(self, subscription: LogSubscription) -> None:
        subscription.closed = True
        with self._lock:
            self._subscribers.discard(subscription)

    def _drain(self) -> None:
        while True:
            with self._lock:
                if not self._pending:
                    self._drain_scheduled = False
                    return
                entry = self._pending.popleft()
                subscribers = list(self._subscribers)
            for sub in subscribers:
                self._fanout(sub, entry)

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
