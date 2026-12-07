from __future__ import annotations

from fastapi import APIRouter, File, Form, Query, Request, UploadFile
from fastapi.responses import JSONResponse, Response

from ..api_schemas import ErrorResponse, OkResponse
from ..db_admin_service import DbAdminError, DbAdminService
from ..schemas import (
    DeleteResponse,
    ExportRequest,
    ImportResponse,
    ImportStrategy,
    PurlCreateRequest,
    PurlDeleteRequest,
    PurlListParams,
    PurlListResponse,
    PurlUpdateRequest,
)

router = APIRouter()


@router.get("/api/v1/db/resolvers", response_model=list[str])
async def list_resolvers_endpoint(request: Request):
    service: DbAdminService = request.app.state.db_admin_service
    resolvers = await service.list_resolvers()
    return JSONResponse(status_code=200, content=resolvers)


@router.get("/api/v1/db/purls", response_model=PurlListResponse)
async def list_purls_endpoint(request: Request, params: PurlListParams = Query()):
    service: DbAdminService = request.app.state.db_admin_service
    response = await service.list_purls(params)
    return JSONResponse(status_code=200, content=response.model_dump())


@router.patch(
    "/api/v1/db/purls/{purl:path}",
    response_model=OkResponse,
    responses={
        400: {"model": ErrorResponse, "description": "invalid_update"},
        404: {"model": ErrorResponse, "description": "purl_not_found"},
    },
)
async def update_purl_endpoint(
    purl: str, body: PurlUpdateRequest, request: Request
):
    service: DbAdminService = request.app.state.db_admin_service
    ok, error_msg = await service.update_purl(purl, body)
    if not ok:
        status = 404 if error_msg == "PURL not found" else 400
        return JSONResponse(
            status_code=status,
            content={"error": "purl_not_found" if status == 404 else "invalid_update"},
        )
    return JSONResponse(status_code=200, content={"ok": True})


@router.post(
    "/api/v1/db/purls",
    status_code=201,
    response_model=OkResponse,
    responses={
        400: {"model": ErrorResponse, "description": "invalid_purl"},
        409: {"model": ErrorResponse, "description": "purl_exists"},
    },
)
async def create_purl_endpoint(body: PurlCreateRequest, request: Request):
    service: DbAdminService = request.app.state.db_admin_service
    ok, error_tag = await service.create_purl(body.purl, body.repository_url)

    if error_tag == "purl_exists":
        return JSONResponse(status_code=409, content={"error": "purl_exists"})

    if error_tag and error_tag.startswith("invalid_purl:"):
        detail = error_tag.split(":", 1)[1]
        return JSONResponse(status_code=400, content={"error": "invalid_purl", "detail": detail})

    return JSONResponse(status_code=201, content={"ok": True})


@router.delete("/api/v1/db/purls", response_model=DeleteResponse)
async def delete_purls_endpoint(body: PurlDeleteRequest, request: Request):
    service: DbAdminService = request.app.state.db_admin_service
    deleted = await service.delete_purls(body.purls)
    return JSONResponse(status_code=200, content={"deleted": deleted})


@router.post(
    "/api/v1/db/import",
    response_model=ImportResponse,
    responses={400: {"model": ErrorResponse, "description": "invalid_csv"}},
)
async def import_csv_endpoint(
    request: Request,
    file: UploadFile = File(...),
    strategy: ImportStrategy = Form(...),
):
    raw = await file.read()
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        return JSONResponse(
            status_code=400,
            content={"error": "invalid_csv"},
        )

    service: DbAdminService = request.app.state.db_admin_service
    try:
        result = await service.import_csv(text, strategy)
    except DbAdminError as e:
        return JSONResponse(
            status_code=e.status_code,
            content={"error": "invalid_csv"},
        )
    return JSONResponse(status_code=200, content=result.model_dump())


@router.post(
    "/api/v1/db/export",
    response_class=Response,
    responses={
        200: {
            "content": {
                "text/csv": {"schema": {"type": "string", "format": "binary"}}
            }
        }
    },
)
async def export_csv_endpoint(
    request: Request,
    body: ExportRequest,
):
    service: DbAdminService = request.app.state.db_admin_service
    csv_text = await service.export_selected_csv(body.purls)
    csv_bytes = csv_text.encode("utf-8")
    return Response(
        content=csv_bytes,
        media_type="text/csv",
        headers={"Content-Disposition": 'attachment; filename="purls_export.csv"'},
    )
