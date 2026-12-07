from __future__ import annotations

import asyncio
import logging
import pathlib
from contextlib import asynccontextmanager

import asyncpg
import uvicorn
from fastapi import FastAPI
from starlette.exceptions import HTTPException
from starlette.staticfiles import StaticFiles

from .config import searxng_settings, settings, storage_settings
from .db_admin_service import DbAdminService
from .ignore_patterns_store import IgnorePatternsStore
from .job_manager import JobManager
from .log_buffer import LogBuffer, install_capture_handler, remove_capture_handler
from .logging_config import configure_logging, redact_url
from .resolver.factory import build_resolvers
from .router import router
from .sbom_fix_options_store import SbomFixOptionsStore
from .service import PurlResolutionService
from .settings_store import SettingsStore
from .source_archive.service import SourceArchiveService
from .storage.inmemory import InMemoryCache
from .storage.inmemory_source_archive import InMemorySourceArchiveStorage
from .storage.postgres import PostgresCache, create_pool
from .storage.postgres_source_archive import PostgresSourceArchiveStorage
from .url_validation_cache import UrlValidationCache
from .url_validator import enable_child_subreaper, reap_orphaned_processes
from .validation_service import UrlValidationService
from .version import get_app_version


class SPAStaticFiles(StaticFiles):
    async def get_response(self, path: str, scope):
        try:
            return await super().get_response(path, scope)
        except HTTPException:
            if self.html:
                return await super().get_response("index.html", scope)
            raise

logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    enable_child_subreaper()
    app.state.settings_store = SettingsStore()
    app.state.ignore_patterns_store = IgnorePatternsStore()
    app.state.sbom_fix_options_store = SbomFixOptionsStore()
    app_settings = app.state.settings_store.load()
    configure_logging(app_settings.log_level_as_int())
    app.state.log_buffer = LogBuffer()
    app.state.log_capture_handler = install_capture_handler(app.state.log_buffer)
    pool = None
    expire_task: asyncio.Task[None] | None = None
    reap_task: asyncio.Task[None] | None = None
    try:
        try:
            pool = await create_pool()
            app.state.storage = PostgresCache(pool)
            app.state.source_archive_storage = PostgresSourceArchiveStorage(pool)
            logger.info(
                "Connected to PostgreSQL at %s", redact_url(storage_settings.url)
            )
        except (asyncpg.InvalidCatalogNameError, OSError, Exception):
            logger.warning(
                "PostgreSQL unavailable, falling back to in-memory cache", exc_info=True
            )
            app.state.storage = InMemoryCache()
            app.state.source_archive_storage = InMemorySourceArchiveStorage()

        VALIDATION_CACHE_DIR = "/app/data/url_cache"
        validation_cache = UrlValidationCache(VALIDATION_CACHE_DIR)
        app.state.validation_cache = validation_cache

        app.state.resolvers = build_resolvers(
            settings, app_settings, searxng_settings.url
        )
        app.state.db_admin_service = DbAdminService(app.state.storage)
        app.state.validation_service = UrlValidationService(
            app.state.settings_store, validation_cache
        )
        app.state.resolution_service = PurlResolutionService(
            storage=app.state.storage,
            resolvers=app.state.resolvers,
            settings_store=app.state.settings_store,
            validation_service=app.state.validation_service,
        )
        app.state.source_archive_service = SourceArchiveService(
            storage=app.state.source_archive_storage,
            settings_store=app.state.settings_store,
        )

        # Job manager for async SBOM enrichment
        if isinstance(app.state.storage, PostgresCache):
            app.state.job_manager = JobManager(
                pool=pool,
                resolution_service=app.state.resolution_service,
                job_ttl_hours=app_settings.job_ttl_hours,
            )
            await app.state.job_manager.start()
            logger.info("Job manager started")
        else:
            logger.warning("PostgreSQL unavailable — job queue disabled")
            app.state.job_manager = None

        spa_dir = pathlib.Path("/app/frontend/dist")
        if spa_dir.is_dir():
            app.mount("/", SPAStaticFiles(directory=str(spa_dir), html=True), name="spa")
            logger.info("Serving SPA from %s", spa_dir)
        else:
            logger.warning("No SPA directory found — frontend will not be served")

        logger.info(
            "Configured resolvers: %s",
            ", ".join(r.name for r in app.state.resolvers),
        )
        logger.info(
            "Feature flags: ecosystems=%s librariesio=%s depsdev=%s apk=%s llm=%s",
            app_settings.ecosystems_enabled,
            app_settings.librariesio_enabled,
            app_settings.depsdev_enabled,
            app_settings.apk_resolver_enabled,
            app_settings.llm_resolver_enabled,
        )
        logger.info(
            "Log level: %s", logging.getLevelName(app_settings.log_level_as_int())
        )

        async def _expire_url_cache():
            while True:
                await asyncio.sleep(86400)
                current_settings = app.state.settings_store.load()
                max_age = current_settings.revalidation_cooldown_hours * 3600
                app.state.validation_cache.expire(max_age)

        async def _reap_orphaned_zombies():
            while True:
                await asyncio.sleep(1.0)
                try:
                    reap_orphaned_processes()
                except Exception:
                    logger.warning(
                        "Failed to reap orphaned processes", exc_info=True
                    )

        expire_task = asyncio.create_task(_expire_url_cache())
        reap_task = asyncio.create_task(_reap_orphaned_zombies())

        yield
    finally:
        remove_capture_handler(app.state.log_capture_handler)
        if reap_task is not None:
            reap_task.cancel()
        if expire_task is not None:
            expire_task.cancel()
        job_manager = getattr(app.state, "job_manager", None)
        if job_manager is not None:
            await job_manager.stop()
        if pool is not None:
            await pool.close()


app = FastAPI(
    title="sbom-helper",
    description="PURL resolution and SBOM normalization service.",
    version=get_app_version(),
    lifespan=lifespan,
)
app.include_router(router)

configure_logging(logging.INFO)


def main() -> None:
    import os

    ssl_keyfile = os.environ.get("SSL_KEYFILE")
    ssl_certfile = os.environ.get("SSL_CERTFILE")

    kwargs: dict = {
        "host": "0.0.0.0",
        "port": 8443,
        "reload": True,
    }

    if ssl_keyfile and ssl_certfile:
        kwargs["ssl_keyfile"] = ssl_keyfile
        kwargs["ssl_certfile"] = ssl_certfile

    uvicorn.run("purl_resolver.main:app", **kwargs)


if __name__ == "__main__":
    main()
