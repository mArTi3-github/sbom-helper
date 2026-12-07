from __future__ import annotations

from fastapi import APIRouter
from fastapi.responses import JSONResponse

from ..version import get_build_info

router = APIRouter()


@router.get("/api/v1/version")
async def version() -> JSONResponse:
    return JSONResponse(content=get_build_info())
