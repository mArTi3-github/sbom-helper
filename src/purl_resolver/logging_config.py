from __future__ import annotations

import re
from urllib.parse import urlsplit, urlunsplit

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
