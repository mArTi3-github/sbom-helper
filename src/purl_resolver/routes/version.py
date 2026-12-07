from __future__ import annotations

from fastapi import APIRouter
from fastapi.responses import JSONResponse

from ..api_schemas import VersionResponse
from ..version import get_build_info

router = APIRouter()


@router.get("/api/v1/version", response_model=VersionResponse)
async def version() -> JSONResponse:
    return JSONResponse(content=get_build_info())
