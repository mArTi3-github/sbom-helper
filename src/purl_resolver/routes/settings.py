from __future__ import annotations

import logging
from typing import Literal

import httpx
from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from ..api_schemas import ErrorResponse, SettingsResponse, StatusResponse
from ..config import searxng_settings, settings
from ..logging_config import configure_logging
from ..resolver.factory import build_resolvers
from ..settings_store import SettingsStore
from ..validation_service import UrlValidationService

router = APIRouter()
logger = logging.getLogger(__name__)


async def validate_librariesio_key(api_key: str) -> bool:
    try:
        async with httpx.AsyncClient(timeout=10.0) as client:
            response = await client.get(
                "https://libraries.io/api/platforms",
                params={"api_key": api_key},
            )
            return response.status_code == 200
    except httpx.HTTPError:
        return True


class SettingsUpdate(BaseModel):
    validate_db_urls: bool | None = None
    validate_sbom_refs: bool | None = None
    sbom_multiple_vcs_behavior: str | None = Field(None, pattern="^(keep-first|keep-all)$")
    url_validation_timeout: int | None = Field(None, ge=1, le=60)
    librariesio_enabled: bool | None = None
    librariesio_api_key: str | None = None
    depsdev_enabled: bool | None = None
    apk_resolver_enabled: bool | None = None
    ecosystems_enabled: bool | None = None
    ecosystems_api_key: str | None = None
    ecosystems_max_requests_per_second: float | None = Field(None, ge=0.1, le=100)
    revalidation_cooldown_hours: int | None = Field(None, ge=0, le=720)
    retry_max_attempts: int | None = Field(None, ge=1, le=10)
    retry_base_cooldown_seconds: float | None = Field(None, ge=0.5, le=120.0)
    log_level: str | None = Field(None, pattern="^(DEBUG|INFO|WARNING|ERROR|CRITICAL)$")
    batch_semaphore_limit: int | None = Field(None, ge=1, le=100)
    batch_max_items: int | None = Field(None, ge=1, le=1000)
    connectivity_url: str | None = None
    connectivity_timeout: int | None = Field(None, ge=1, le=30)
    json_indent: Literal[1, 2, 4] | None = Field(None)
    job_ttl_hours: int | None = Field(None, ge=1, le=720)
    llm_resolver_enabled: bool | None = None
    llm_resolver_base_url: str | None = Field(None, pattern=r"^https?://.+")
    llm_resolver_api_key: str | None = None
    llm_resolver_model: str | None = None
    llm_resolver_attempts_count: int | None = Field(None, ge=1, le=10)
    llm_resolver_timeout: float | None = Field(None, ge=1, le=600)
    llm_resolver_verify_ssl: bool | None = None
    llm_resolver_ca_bundle: str | None = None
    llm_resolver_max_tool_rounds: int | None = Field(None, ge=1, le=10)
    source_archive_timeout: float | None = Field(None, ge=1, le=300)
    source_archive_concurrency: int | None = Field(None, ge=1, le=50)


def _rebuild_resolvers(request: Request) -> None:
    store: SettingsStore = request.app.state.settings_store
    app_settings = store.load()
    resolvers = build_resolvers(settings, app_settings, searxng_settings.url)
    request.app.state.resolvers = resolvers
    service = getattr(request.app.state, "resolution_service", None)
    if service is not None:
        service.set_resolvers(resolvers)


def _reconfigure_logging(request: Request) -> None:
    store: SettingsStore = request.app.state.settings_store
    app_settings = store.load()
    configure_logging(app_settings.log_level_as_int())


@router.get("/api/v1/settings", response_model=SettingsResponse)
async def get_settings(request: Request) -> JSONResponse:
    store: SettingsStore = request.app.state.settings_store
    app_settings = store.load()
    return JSONResponse(content={
        "validate_db_urls": app_settings.validate_db_urls,
        "validate_sbom_refs": app_settings.validate_sbom_refs,
        "sbom_multiple_vcs_behavior": app_settings.sbom_multiple_vcs_behavior,
        "url_validation_timeout": app_settings.url_validation_timeout,
        "revalidation_cooldown_hours": app_settings.revalidation_cooldown_hours,
        "retry_max_attempts": app_settings.retry_max_attempts,
        "retry_base_cooldown_seconds": app_settings.retry_base_cooldown_seconds,
        "log_level": app_settings.log_level,
        "librariesio_enabled": app_settings.librariesio_enabled,
        "depsdev_enabled": app_settings.depsdev_enabled,
        "apk_resolver_enabled": app_settings.apk_resolver_enabled,
        "ecosystems_enabled": app_settings.ecosystems_enabled,
        "ecosystems_max_requests_per_second": app_settings.ecosystems_max_requests_per_second,
        "batch_semaphore_limit": app_settings.batch_semaphore_limit,
        "batch_max_items": app_settings.batch_max_items,
        "connectivity_url": app_settings.connectivity_url,
        "connectivity_timeout": app_settings.connectivity_timeout,
        "json_indent": app_settings.json_indent,
        "job_ttl_hours": app_settings.job_ttl_hours,
        "llm_resolver_enabled": app_settings.llm_resolver_enabled,
        "llm_resolver_base_url": app_settings.llm_resolver_base_url,
        "llm_resolver_model": app_settings.llm_resolver_model,
        "llm_resolver_attempts_count": app_settings.llm_resolver_attempts_count,
        "llm_resolver_timeout": app_settings.llm_resolver_timeout,
        "llm_resolver_verify_ssl": app_settings.llm_resolver_verify_ssl,
        "llm_resolver_ca_bundle": app_settings.llm_resolver_ca_bundle,
        "llm_resolver_max_tool_rounds": app_settings.llm_resolver_max_tool_rounds,
        "source_archive_timeout": app_settings.source_archive_timeout,
        "source_archive_concurrency": app_settings.source_archive_concurrency,
        "token_set": {
            "librariesio_api_key": app_settings.librariesio_api_key is not None,
            "ecosystems_api_key": app_settings.ecosystems_api_key is not None,
            "llm_resolver_api_key": app_settings.llm_resolver_api_key is not None,
        },
    })


@router.patch(
    "/api/v1/settings",
    response_model=SettingsResponse,
    responses={400: {"model": ErrorResponse, "description": "invalid_token"}},
)
async def update_settings(body: SettingsUpdate, request: Request) -> JSONResponse:
    store: SettingsStore = request.app.state.settings_store
    current = store.load()
    update_data = body.model_dump(exclude_unset=True)

    if "librariesio_api_key" in update_data:
        key_value = update_data["librariesio_api_key"]
        if key_value is None:
            pass
        elif key_value == "":
            del update_data["librariesio_api_key"]
        else:
            if not await validate_librariesio_key(key_value):
                return JSONResponse(
                    status_code=400,
                    content={"error": "invalid_token"},
                )

    if (
        "llm_resolver_max_tool_rounds" in update_data
        and update_data["llm_resolver_max_tool_rounds"] is None
    ):
        del update_data["llm_resolver_max_tool_rounds"]

    if "log_level" in update_data and update_data["log_level"] is None:
        del update_data["log_level"]

    if update_data:
        updated = current.model_copy(update=update_data)
        store.save(updated)
        logger.info("Settings updated: %s", ", ".join(sorted(update_data)))
        if "log_level" in update_data:
            logger.info("Log level changed to %s", update_data["log_level"])
    else:
        updated = current

    _rebuild_resolvers(request)
    _reconfigure_logging(request)

    if "job_ttl_hours" in update_data:
        jm = getattr(request.app.state, "job_manager", None)
        if jm is not None:
            jm.update_ttl(update_data["job_ttl_hours"])

    return JSONResponse(content={
        "validate_db_urls": updated.validate_db_urls,
        "validate_sbom_refs": updated.validate_sbom_refs,
        "sbom_multiple_vcs_behavior": updated.sbom_multiple_vcs_behavior,
        "url_validation_timeout": updated.url_validation_timeout,
        "revalidation_cooldown_hours": updated.revalidation_cooldown_hours,
        "retry_max_attempts": updated.retry_max_attempts,
        "retry_base_cooldown_seconds": updated.retry_base_cooldown_seconds,
        "log_level": updated.log_level,
        "librariesio_enabled": updated.librariesio_enabled,
        "depsdev_enabled": updated.depsdev_enabled,
        "apk_resolver_enabled": updated.apk_resolver_enabled,
        "ecosystems_enabled": updated.ecosystems_enabled,
        "ecosystems_max_requests_per_second": updated.ecosystems_max_requests_per_second,
        "batch_semaphore_limit": updated.batch_semaphore_limit,
        "batch_max_items": updated.batch_max_items,
        "connectivity_url": updated.connectivity_url,
        "connectivity_timeout": updated.connectivity_timeout,
        "json_indent": updated.json_indent,
        "job_ttl_hours": updated.job_ttl_hours,
        "llm_resolver_enabled": updated.llm_resolver_enabled,
        "llm_resolver_base_url": updated.llm_resolver_base_url,
        "llm_resolver_model": updated.llm_resolver_model,
        "llm_resolver_attempts_count": updated.llm_resolver_attempts_count,
        "llm_resolver_timeout": updated.llm_resolver_timeout,
        "llm_resolver_verify_ssl": updated.llm_resolver_verify_ssl,
        "llm_resolver_ca_bundle": updated.llm_resolver_ca_bundle,
        "llm_resolver_max_tool_rounds": updated.llm_resolver_max_tool_rounds,
        "source_archive_timeout": updated.source_archive_timeout,
        "source_archive_concurrency": updated.source_archive_concurrency,
        "token_set": {
            "librariesio_api_key": updated.librariesio_api_key is not None,
            "ecosystems_api_key": updated.ecosystems_api_key is not None,
            "llm_resolver_api_key": updated.llm_resolver_api_key is not None,
        },
    })


@router.post(
    "/api/v1/settings/clear-validation-cache",
    response_model=StatusResponse,
)
async def clear_validation_cache(request: Request) -> JSONResponse:
    vs: UrlValidationService = request.app.state.validation_service
    vs.clear_cache()
    return JSONResponse(status_code=200, content={"status": "ok"})



