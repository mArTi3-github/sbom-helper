from __future__ import annotations

import logging
import re
import sys
import traceback
from contextlib import contextmanager
from contextvars import ContextVar
from datetime import datetime, timezone
from typing import Iterator
from urllib.parse import urlsplit, urlunsplit

_job_id: ContextVar[str | None] = ContextVar("sbom_helper_job_id", default=None)

_SECRET_NAME = (
    r"(?:api[_-]?key|access[_-]?token|token|secret|password|passwd|pwd"
    r"|private[_-]?key|client[_-]?secret|access[_-]?key|auth[_-]?key)"
)

_JSON_RE = re.compile(
    rf'(?i)("(?:{_SECRET_NAME}|authorization)"\s*:\s*)"[^"]*"'
)
_AUTH_RE = re.compile(
    r"""(?ix)
    \b(authorization)\b
    (['"]?)
    (\s*[=:]\s*)
    (?:
        "(?:[^"\\]|\\.)*"?
      | '(?:[^'\\]|\\.)*'?
      | [^\r\n,;&]+
    )
    """
)
_BEARER_RE = re.compile(r"(?i)\bBearer\s+[A-Za-z0-9._~+/\-]+=*")
_KV_RE = re.compile(
    rf"""(?ix)
    \b({_SECRET_NAME})\b
    (['"]?)
    (\s*[=:]\s*)
    (?:
        "(?:[^"\\]|\\.)*"?
      | '(?:[^'\\]|\\.)*'?
      | [^&\s"',;]+
    )
    """
)
_USERINFO_RE = re.compile(r"(?i)([a-z][a-z0-9+.\-]*://)[^/\s:@]+(?::[^@\s/]+)?@")


def redact_text(text: str) -> str:
    if not text:
        return text
    text = _AUTH_RE.sub(r"\1\2\3***", text)
    text = _KV_RE.sub(r"\1\2\3***", text)
    text = _JSON_RE.sub(r'\1"***"', text)
    text = _BEARER_RE.sub("Bearer ***", text)
    text = _USERINFO_RE.sub(r"\1", text)
    return text


class RedactingFilter(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        record.msg = redact_text(str(record.msg))
        record.args = _redact_args(record.args)
        if record.exc_text:
            record.exc_text = redact_text(record.exc_text)
        elif record.exc_info:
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
