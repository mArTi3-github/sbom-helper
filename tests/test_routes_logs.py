from __future__ import annotations

import asyncio
import json
import logging

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from starlette.requests import Request

from purl_resolver.log_buffer import LogBuffer, LogSubscription
from purl_resolver.routes.logs import _log_event_stream, router, stream_logs


def _record(msg: str, level: int = logging.INFO, name: str = "purl_resolver.service"):
    return logging.LogRecord(name, level, __file__, 1, msg, (), None)


def _client(buffer: LogBuffer) -> TestClient:
    app = FastAPI()
    app.state.log_buffer = buffer
    app.include_router(router)
    return TestClient(app)


def _request(app: FastAPI, headers: list[tuple[bytes, bytes]] | None = None) -> Request:
    scope = {
        "type": "http",
        "method": "GET",
        "path": "/api/v1/logs/stream",
        "headers": headers or [],
        "query_string": b"",
        "app": app,
    }
    return Request(scope, receive=lambda: None)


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
async def test_stream_log_event_includes_event_id() -> None:
    buffer = LogBuffer()
    entry = buffer.append(_record("identified"))
    gen = _log_event_stream(buffer, None, 10)
    assert "event: hello" in await anext(gen)
    line = await anext(gen)
    assert "event: log" in line
    assert f"id: {buffer.session_id}:{entry.seq}" in line
    await gen.aclose()


@pytest.mark.asyncio
async def test_stream_emits_dropped_event(monkeypatch) -> None:
    buffer = LogBuffer()
    subscription = LogSubscription(
        queue=asyncio.Queue(),
        backlog=[],
        gap_reason=None,
        last_seq=0,
        dropped=2,
    )
    monkeypatch.setattr(buffer, "subscribe", lambda *_a, **_k: subscription)
    gen = _log_event_stream(buffer, None, 0)
    assert "event: hello" in await anext(gen)
    dropped = await anext(gen)
    assert "event: dropped" in dropped
    assert '{"count":2}' in dropped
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
    response = asyncio.run(stream_logs(request, initial=0, after=None))
    assert response.media_type == "text/event-stream"
    assert response.headers["cache-control"] == "no-cache"


def test_stream_unavailable_without_buffer() -> None:
    app = FastAPI()
    response = asyncio.run(stream_logs(_request(app), initial=0, after=None))
    assert response.status_code == 503
    assert json.loads(response.body) == {"error": "logs_unavailable"}


@pytest.mark.asyncio
async def test_stream_last_event_id_header_wins_over_after() -> None:
    buffer = LogBuffer()
    buffer.append(_record("x"))
    app = FastAPI()
    app.state.log_buffer = buffer
    request = _request(app, headers=[(b"last-event-id", b"other:1")])
    response = await stream_logs(request, initial=0, after=f"{buffer.session_id}:0")
    gen = response.body_iterator
    assert "event: hello" in await anext(gen)
    reset = await anext(gen)
    assert "event: reset" in reset
    await gen.aclose()


def test_stream_headers_disable_buffering() -> None:
    app = FastAPI()
    app.state.log_buffer = LogBuffer()
    response = asyncio.run(stream_logs(_request(app), initial=0, after=None))
    assert response.headers["x-accel-buffering"] == "no"
