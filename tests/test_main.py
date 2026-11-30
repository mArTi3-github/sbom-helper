from __future__ import annotations

import asyncio
import logging
from collections.abc import Iterator
from contextlib import contextmanager
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from purl_resolver.log_buffer import LogBuffer
from purl_resolver.logging_config import configure_logging
from purl_resolver.resolver.librariesio import LibrariesIoResolver
from purl_resolver.resolver.purl2repo import Purl2RepoResolver
from purl_resolver.settings_store import AppSettings

_MANAGED_LOGGERS = (
    "uvicorn",
    "uvicorn.error",
    "uvicorn.access",
    "httpx",
    "httpcore",
    "asyncio",
)


@contextmanager
def _preserve_logging_state() -> Iterator[logging.Logger]:
    root = logging.getLogger()
    saved_handlers = list(root.handlers)
    saved_level = root.level
    saved_loggers = {
        name: (
            logging.getLogger(name).level,
            logging.getLogger(name).propagate,
            list(logging.getLogger(name).handlers),
        )
        for name in _MANAGED_LOGGERS
    }
    try:
        yield root
    finally:
        root.handlers = saved_handlers
        root.setLevel(saved_level)
        for name, (level, propagate, handlers) in saved_loggers.items():
            managed = logging.getLogger(name)
            managed.setLevel(level)
            managed.propagate = propagate
            managed.handlers = handlers


def test_app_registers_logs_routes() -> None:
    from purl_resolver.main import app

    paths = {getattr(route, "path", "") for route in app.routes}
    assert "/api/v1/logs/history" in paths
    assert "/api/v1/logs/stream" in paths


def test_lifespan_installs_and_removes_capture_handler(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from purl_resolver.main import app, lifespan

    async def unavailable_pool() -> None:
        raise OSError("no db in tests")

    monkeypatch.setattr("purl_resolver.main.create_pool", unavailable_pool)
    monkeypatch.setattr("purl_resolver.main.build_resolvers", lambda *a, **k: [])
    monkeypatch.setattr(
        "purl_resolver.main.UrlValidationCache",
        lambda _path: SimpleNamespace(expire=lambda *_a, **_k: None),
    )

    with _preserve_logging_state() as root:

        async def run() -> None:
            async with lifespan(app):
                buffer = app.state.log_buffer
                handler = app.state.log_capture_handler
                assert isinstance(buffer, LogBuffer)
                assert root.handlers[0] is handler
                logging.getLogger("purl_resolver.test").info("capture-probe")
                assert any(
                    entry.message == "capture-probe" for entry in buffer.history()
                )
                configure_logging(logging.DEBUG)
                assert root.handlers[0] is handler
            assert handler not in root.handlers

        asyncio.run(run())


def test_lifespan_removes_capture_handler_on_startup_failure(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from purl_resolver.main import app, lifespan

    async def unavailable_pool() -> None:
        raise OSError("no db in tests")

    def fail_build_resolvers(*_args: object, **_kwargs: object) -> list[object]:
        active = [
            handler
            for handler in logging.getLogger().handlers
            if getattr(handler, "_sbom_log_capture", False)
        ]
        assert active, "capture handler should be installed before resolvers fail"
        raise RuntimeError("resolver construction failed")

    monkeypatch.setattr("purl_resolver.main.create_pool", unavailable_pool)
    monkeypatch.setattr("purl_resolver.main.build_resolvers", fail_build_resolvers)
    monkeypatch.setattr(
        "purl_resolver.main.UrlValidationCache",
        lambda _path: SimpleNamespace(expire=lambda *_a, **_k: None),
    )

    with _preserve_logging_state() as root:

        async def run() -> None:
            with pytest.raises(RuntimeError, match="resolver construction failed"):
                async with lifespan(app):
                    pass
            marked = [
                handler
                for handler in root.handlers
                if getattr(handler, "_sbom_log_capture", False)
            ]
            assert marked == []

        asyncio.run(run())


class TestResolverRegistration:
    def test_librariesio_registered_when_enabled(self) -> None:
        mock_store = MagicMock()
        mock_store.load.return_value = AppSettings(
            librariesio_enabled=True,
            librariesio_api_key="test_key",
        )

        resolvers = []
        settings = mock_store.load()
        resolvers.append(Purl2RepoResolver())
        if settings.librariesio_enabled and settings.librariesio_api_key:
            resolvers.append(LibrariesIoResolver(api_key=settings.librariesio_api_key))

        assert len(resolvers) == 2
        assert isinstance(resolvers[1], LibrariesIoResolver)

    def test_librariesio_not_registered_when_disabled(self) -> None:
        mock_store = MagicMock()
        mock_store.load.return_value = AppSettings(
            librariesio_enabled=False,
            librariesio_api_key=None,
        )
        settings = mock_store.load()

        resolvers = [Purl2RepoResolver()]
        if settings.librariesio_enabled and settings.librariesio_api_key:
            resolvers.append(LibrariesIoResolver(api_key=settings.librariesio_api_key))

        assert len(resolvers) == 1

    def test_librariesio_not_registered_without_key(self) -> None:
        mock_store = MagicMock()
        mock_store.load.return_value = AppSettings(
            librariesio_enabled=True,
            librariesio_api_key=None,
        )
        settings = mock_store.load()

        resolvers = [Purl2RepoResolver()]
        if settings.librariesio_enabled and settings.librariesio_api_key:
            resolvers.append(LibrariesIoResolver(api_key=settings.librariesio_api_key))

        assert len(resolvers) == 1


