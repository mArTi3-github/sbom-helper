from __future__ import annotations

from fastapi import APIRouter
from fastapi.responses import JSONResponse

from .api_schemas import HealthResponse
from .routes.db_admin import router as db_admin_router
from .routes.ignore_patterns import router as ignore_patterns_router
from .routes.images_list import router as images_list_router
from .routes.jobs import router as jobs_router
from .routes.logs import router as logs_router
from .routes.resolve import router as resolve_router
from .routes.sbom_fix import router as sbom_fix_router
from .routes.settings import router as settings_router
from .routes.version import router as version_router

router = APIRouter()

router.include_router(resolve_router, tags=["resolve"])
router.include_router(jobs_router, tags=["jobs"])
router.include_router(db_admin_router, tags=["db-admin"])
router.include_router(settings_router, tags=["settings"])
router.include_router(images_list_router, tags=["images-list"])
router.include_router(ignore_patterns_router, tags=["sbom"])
router.include_router(sbom_fix_router, tags=["sbom"])
router.include_router(logs_router, tags=["logs"])
router.include_router(version_router, tags=["version"])


@router.get("/health", response_model=HealthResponse, tags=["health"])
async def health() -> JSONResponse:
    return JSONResponse(content={"status": "ok"})
