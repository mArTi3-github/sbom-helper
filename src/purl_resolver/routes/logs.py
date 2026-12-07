from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator

from fastapi import APIRouter, Query, Request
from fastapi.responses import JSONResponse, StreamingResponse

from ..api_schemas import ErrorResponse, LogHistoryResponse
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


@router.get(
    "/api/v1/logs/history",
    response_model=LogHistoryResponse,
    responses={503: {"model": ErrorResponse, "description": "logs_unavailable"}},
)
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
    return JSONResponse(
        content={
            **buffer.snapshot_meta(),
            "entries": [entry.to_dict() for entry in entries],
        }
    )


async def _log_event_stream(
    buffer: LogBuffer,
    token: str | None,
    initial: int,
    heartbeat: float = HEARTBEAT_SECONDS,
) -> AsyncIterator[str]:
    subscription = buffer.subscribe(token, initial)
    try:
        yield format_sse_event("hello", buffer.snapshot_meta())
        if subscription.gap_reason:
            reset = {"reason": subscription.gap_reason, **buffer.snapshot_meta()}
            yield format_sse_event("reset", reset)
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


@router.get(
    "/api/v1/logs/stream",
    response_model=None,
    response_class=StreamingResponse,
    responses={
        200: {
            "content": {
                "text/event-stream": {"schema": {"type": "string"}}
            }
        },
        503: {"model": ErrorResponse, "description": "logs_unavailable"},
    },
)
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
