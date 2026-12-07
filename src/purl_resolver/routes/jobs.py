from __future__ import annotations

import json
import logging
import os
from pathlib import Path
from typing import TYPE_CHECKING

from fastapi import APIRouter, File, Form, Request, UploadFile, status
from fastapi.responses import FileResponse, JSONResponse, PlainTextResponse

from ..api_schemas import (
    ErrorResponse,
    JobCancelResponse,
    JobCreatedResponse,
    JobDeletedResponse,
    JobDetailResponse,
    JobListResponse,
)
from ..config import sbom_settings

if TYPE_CHECKING:
    from ..job_manager import JobManager

logger = logging.getLogger(__name__)

router = APIRouter()

_UNAVAILABLE = JSONResponse(
    status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
    content={"error": "job_queue_unavailable"},
)


def _get_manager(request: Request) -> JobManager | None:
    return getattr(request.app.state, "job_manager", None)


@router.post(
    "/api/v1/jobs/sbom-enrich",
    status_code=status.HTTP_202_ACCEPTED,
    response_model=JobCreatedResponse,
    responses={
        400: {"model": ErrorResponse, "description": "invalid_json"},
        413: {"model": ErrorResponse, "description": "file_too_large"},
        503: {"model": ErrorResponse, "description": "job_queue_unavailable"},
    },
)
async def create_sbom_enrich_job(
    request: Request,
    file: UploadFile = File(...),
    remove_unresolved_no_subcomponents: bool = Form(False),
    ignore_patterns: str | None = Form(None),
) -> JSONResponse:
    raw = await file.read()
    if len(raw) > sbom_settings.max_file_size:
        return JSONResponse(
            status_code=status.HTTP_413_CONTENT_TOO_LARGE,
            content={
                "error": "file_too_large",
                "max_size_mb": sbom_settings.max_file_size // (1024 * 1024),
            },
        )

    try:
        json.loads(raw)
    except json.JSONDecodeError:
        return JSONResponse(status_code=400, content={"error": "invalid_json"})

    parsed_patterns = None
    if ignore_patterns:
        try:
            parsed_patterns = json.loads(ignore_patterns)
            if not isinstance(parsed_patterns, list):
                parsed_patterns = None
        except json.JSONDecodeError:
            parsed_patterns = None

    params = {
        "remove_unresolved_no_subcomponents": remove_unresolved_no_subcomponents,
    }
    if parsed_patterns:
        params["ignore_patterns"] = parsed_patterns

    manager = _get_manager(request)
    if manager is None:
        return _UNAVAILABLE
    job = await manager.create_job(raw, file.filename or "unknown.json", params)

    return JSONResponse(
        content={"job_id": job.id, "status": job.status},
        status_code=status.HTTP_202_ACCEPTED,
    )


@router.get(
    "/api/v1/jobs/{job_id}",
    response_model=JobDetailResponse,
    responses={
        404: {"model": ErrorResponse, "description": "job_not_found"},
        503: {"model": ErrorResponse, "description": "job_queue_unavailable"},
    },
)
async def get_job(request: Request, job_id: str) -> JSONResponse:
    manager = _get_manager(request)
    if manager is None:
        return _UNAVAILABLE
    record = await manager.get_job(job_id)
    if not record:
        return JSONResponse(status_code=404, content={"error": "job_not_found"})
    return JSONResponse(content={
        "job_id": record.id,
        "type": record.type,
        "status": record.status,
        "progress_current": record.progress_current,
        "progress_total": record.progress_total,
        "progress_phase": record.progress_phase,
        "input_filename": record.input_filename,
        "summary": record.get_summary(),
        "results": record.get_results(),
        "error_message": record.error_message,
        "created_at": record.created_at,
        "started_at": record.started_at,
        "finished_at": record.finished_at,
    })


@router.get(
    "/api/v1/jobs/{job_id}/result",
    responses={
        200: {
            "content": {
                "application/json": {
                    "schema": {"type": "string", "format": "binary"}
                }
            }
        },
        400: {"content": {"text/plain": {"schema": {"type": "string"}}}},
        404: {"content": {"text/plain": {"schema": {"type": "string"}}}},
        503: {"content": {"text/plain": {"schema": {"type": "string"}}}},
    },
)
async def download_job_result(request: Request, job_id: str) -> FileResponse:
    manager = _get_manager(request)
    if manager is None:
        return PlainTextResponse("job_queue_unavailable", status_code=503)
    record = await manager.get_job(job_id)
    if not record:
        return PlainTextResponse("job_not_found", status_code=404)
    if record.status != "completed":
        return PlainTextResponse(
            f"result_not_ready: {record.status}", status_code=400,
        )
    path = Path(record.result_path) if record.result_path else None
    if not path or not path.exists():
        return PlainTextResponse("result_file_not_found", status_code=404)
    filename = record.input_filename
    if not filename:
        logger.warning("Job %s has no input_filename, using fallback", job_id)
        filename = "unknown"
    filename = os.path.splitext(filename)[0] + "_enriched.json"
    return FileResponse(
        path=path,
        filename=filename,
        media_type="application/json",
    )


@router.post(
    "/api/v1/jobs/{job_id}/cancel",
    response_model=JobCancelResponse,
    responses={
        404: {"model": ErrorResponse, "description": "job_not_found"},
        409: {"model": ErrorResponse, "description": "job_already_terminal"},
        503: {"model": ErrorResponse, "description": "job_queue_unavailable"},
    },
)
async def cancel_job(request: Request, job_id: str) -> JSONResponse:
    manager = _get_manager(request)
    if manager is None:
        return _UNAVAILABLE
    success = await manager.cancel_job(job_id)
    if not success:
        record = await manager.get_job(job_id)
        if not record:
            return JSONResponse(status_code=404, content={"error": "job_not_found"})
        return JSONResponse(
            status_code=409,
            content={"error": "job_already_terminal", "status": record.status},
        )
    return JSONResponse(content={"job_id": job_id, "status": "cancelled"})


@router.delete(
    "/api/v1/jobs/{job_id}",
    response_model=JobDeletedResponse,
    responses={
        404: {"model": ErrorResponse, "description": "job_not_found"},
        503: {"model": ErrorResponse, "description": "job_queue_unavailable"},
    },
)
async def delete_job(request: Request, job_id: str) -> JSONResponse:
    manager = _get_manager(request)
    if manager is None:
        return _UNAVAILABLE
    success = await manager.delete_job(job_id)
    if not success:
        return JSONResponse(status_code=404, content={"error": "job_not_found"})
    return JSONResponse(content={"job_id": job_id, "deleted": True})


@router.get(
    "/api/v1/jobs",
    response_model=JobListResponse,
    responses={503: {"model": ErrorResponse, "description": "job_queue_unavailable"}},
)
async def list_jobs(
    request: Request,
    limit: int = 20,
    offset: int = 0,
) -> JSONResponse:
    manager = _get_manager(request)
    if manager is None:
        return _UNAVAILABLE
    records = await manager.list_jobs(limit=limit, offset=offset)
    return JSONResponse(content={
        "jobs": [
            {
                "job_id": r.id,
                "type": r.type,
                "status": r.status,
                "progress_current": r.progress_current,
                "progress_total": r.progress_total,
                "progress_phase": r.progress_phase,
                "input_filename": r.input_filename,
                "summary": r.get_summary(),
                "error_message": r.error_message,
                "created_at": r.created_at,
                "started_at": r.started_at,
                "finished_at": r.finished_at,
            }
            for r in records
        ],
    })
