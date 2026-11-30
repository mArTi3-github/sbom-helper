from __future__ import annotations

import asyncio
import logging
import re
import sys

import pytest

from purl_resolver.logging_config import (
    ContextFilter,
    NoiseFilter,
    RedactingFilter,
    RedactingFormatter,
    access_request_target,
    configure_logging,
    current_job_id,
    job_context,
    redact_text,
    redact_url,
)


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


def test_redacts_authorization_basic() -> None:
    out = redact_text("Authorization: Basic dXNlcjpwYXNz")
    assert "dXNlcjpwYXNz" not in out


def test_redacts_quoted_authorization() -> None:
    out = redact_text('Authorization: "Basic dXNlcjpwYXNz"')
    assert "dXNlcjpwYXNz" not in out


def test_redacts_repr_authorization_dict() -> None:
    out = redact_text("{'Authorization': 'Basic dXNlcjpwYXNz'}")
    assert "dXNlcjpwYXNz" not in out


def test_redacts_quoted_value_with_spaces() -> None:
    out = redact_text('password="my secret pass"')
    assert "my secret pass" not in out


def test_redacts_single_quoted_repr_field() -> None:
    out = redact_text("{'token': 'SECRET123'}")
    assert "SECRET123" not in out


def test_redacts_userinfo_in_text() -> None:
    out = redact_text("postgresql://sbom:pw@db:5432/sbom")
    assert "pw@" not in out


def test_redact_url_invalid_returns_placeholder() -> None:
    assert redact_url("https://[broken") == "<invalid-url>"


def test_redacts_unbalanced_quoted_value() -> None:
    out = redact_text("token='abc")
    assert "abc" not in out


def test_redacts_private_key_and_client_secret() -> None:
    out = redact_text("private_key=ABC123 client_secret=DEF456")
    assert "ABC123" not in out
    assert "DEF456" not in out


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


def test_redacting_filter_masks_args() -> None:
    record = logging.LogRecord(
        "x", logging.INFO, __file__, 1, "url=%s",
        ("https://libraries.io/api/GitHub/pip?api_key=SECRET123",), None,
    )
    RedactingFilter().filter(record)
    assert "SECRET123" not in record.getMessage()


def test_redacting_filter_masks_exception_object_arg() -> None:
    record = logging.LogRecord(
        "x", logging.WARNING, __file__, 1, "failed: %s",
        (RuntimeError("url?api_key=SECRET123"),), None,
    )
    RedactingFilter().filter(record)
    assert "SECRET123" not in record.getMessage()
    assert record.args == ()


def test_redacting_filter_preserves_placeholder_shape() -> None:
    record = logging.LogRecord(
        "x", logging.INFO, __file__, 1, "token=%s", ("SECRET123",), None,
    )
    RedactingFilter().filter(record)
    message = record.getMessage()
    assert "SECRET123" not in message
    assert "***" in message
    assert record.args == ()


def test_redacting_filter_masks_msg_and_structured_args() -> None:
    msg_record = logging.LogRecord(
        "x", logging.INFO, __file__, 1, "api_key=SECRET123", (), None,
    )
    RedactingFilter().filter(msg_record)
    assert "SECRET123" not in msg_record.getMessage()

    dict_record = logging.LogRecord(
        "x", logging.INFO, __file__, 1, "payload=%s",
        ({"api_key": "SECRET123"},), None,
    )
    RedactingFilter().filter(dict_record)
    assert "SECRET123" not in dict_record.getMessage()

    list_record = logging.LogRecord(
        "x", logging.INFO, __file__, 1, "payload=%s",
        ([{"client_secret": "SECRET123"}],), None,
    )
    RedactingFilter().filter(list_record)
    assert "SECRET123" not in list_record.getMessage()


def test_redacts_prefixed_secret_key_names() -> None:
    out = redact_text("llm_resolver_api_key=SECRET123 librariesio_api_key=SECRET123")
    assert "SECRET123" not in out
    assert "llm_resolver_api_key=***" in out
    assert "librariesio_api_key=***" in out


def test_redacts_userinfo_with_empty_username() -> None:
    out = redact_text("https://:pw@host/path")
    assert "pw@" not in out


def test_redact_url_preserves_ipv6_brackets() -> None:
    assert redact_url("postgresql://u:p@[::1]:5432/db") == "postgresql://[::1]:5432/db"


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


def test_redacting_filter_rewrites_preexisting_exc_text() -> None:
    record = logging.LogRecord("x", logging.ERROR, __file__, 1, "failed", (), None)
    record.exc_text = "traceback ... api_key=SECRET123"
    RedactingFilter().filter(record)
    assert "SECRET123" not in record.exc_text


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
    out = formatter.format(record)
    assert "purl_resolver." not in out
    assert re.search(r"\bINFO\s+resolver\.ecosystems\s+hi$", out)


def test_formatter_redacts_final_string_without_filter() -> None:
    formatter = RedactingFormatter()
    record = logging.LogRecord(
        "purl_resolver.service", logging.INFO, __file__, 1,
        "leak api_key=SECRET123", (), None,
    )
    assert "SECRET123" not in formatter.format(record)


def test_formatter_handles_record_without_context_filter() -> None:
    formatter = RedactingFormatter()
    record = logging.LogRecord(
        "purl_resolver.service", logging.INFO, __file__, 1, "hi", (), None,
    )
    out = formatter.format(record)
    assert "purl_resolver.service" in out


def test_job_context_resets_after_exception() -> None:
    try:
        with job_context("j1"):
            raise RuntimeError("boom")
    except RuntimeError:
        pass
    assert current_job_id() is None


def test_formatter_uses_epoch_utc() -> None:
    formatter = RedactingFormatter()
    record = logging.LogRecord(
        "purl_resolver.service", logging.INFO, __file__, 1, "hi", (), None,
    )
    record.created = 0
    assert formatter.format(record).startswith("1970-01-01T00:00:00.000Z")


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


def _access_record(method: str, path: str, status: int = 200) -> logging.LogRecord:
    return logging.LogRecord(
        "uvicorn.access", logging.INFO, __file__, 1,
        '%s - "%s %s HTTP/%s" %d',
        ("127.0.0.1:1", method, path, "1.1", status), None,
    )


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


def test_noise_filter_drops_health_and_static() -> None:
    f = NoiseFilter()
    assert f.filter(_access_record("GET", "/health")) is False
    assert f.filter(_access_record("GET", "/assets/index.js")) is False
    assert f.filter(_access_record("GET", "/logo_64x64.png")) is False
    assert f.filter(_access_record("GET", "/favicon.ico")) is False
    assert f.filter(_access_record("GET", "/favicon.png")) is False
    assert f.filter(_access_record("GET", "/apple-touch-icon.png")) is False
    assert f.filter(_access_record("GET", "/icons.svg")) is False


def test_noise_filter_keeps_error_status() -> None:
    f = NoiseFilter()
    assert f.filter(_access_record("GET", "/health", status=500)) is True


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
        n: (
            logging.getLogger(n).level,
            logging.getLogger(n).propagate,
            list(logging.getLogger(n).handlers),
        )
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


def test_second_handler_receives_clean_record() -> None:
    captured: list[logging.LogRecord] = []

    class CaptureHandler(logging.Handler):
        def emit(self, record: logging.LogRecord) -> None:
            captured.append(record)

    handler = CaptureHandler()
    handler.addFilter(RedactingFilter())
    record = logging.LogRecord(
        "redact_probe",
        logging.WARNING,
        __file__,
        1,
        "failed: %s",
        (RuntimeError("url?api_key=SECRET123"),),
        None,
    )
    handler.handle(record)
    assert captured
    assert "SECRET123" not in captured[0].getMessage()
    assert captured[0].args == ()


def test_configure_logging_end_to_end_access_filter(restore_logging, capsys) -> None:
    configure_logging("INFO")
    access = logging.getLogger("uvicorn.access")
    access.info('%s - "%s %s HTTP/%s" %d', "127.0.0.1:1", "GET", "/health", "1.1", 200)
    access.info(
        '%s - "%s %s HTTP/%s" %d', "127.0.0.1:1", "GET", "/api/v1/jobs/abc", "1.1", 200
    )
    out = capsys.readouterr().out
    assert "/health" not in out
    assert "/api/v1/jobs/abc" in out
