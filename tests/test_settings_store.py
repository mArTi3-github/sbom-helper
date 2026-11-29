from __future__ import annotations

import json
import logging
from pathlib import Path

import pytest

from purl_resolver.settings_store import AppSettings, SettingsStore


@pytest.fixture
def tmp_settings_file(tmp_path: Path) -> Path:
    return tmp_path / "settings.json"


@pytest.fixture
def store(tmp_settings_file: Path) -> SettingsStore:
    return SettingsStore(path=tmp_settings_file)


class TestAppSettingsDefaults:
    def test_defaults(self):
        s = AppSettings()
        assert s.validate_db_urls is False
        assert s.url_validation_timeout == 5

    def test_batch_semaphore_limit_default(self):
        s = AppSettings()
        assert s.batch_semaphore_limit == 10

    def test_connectivity_url_default(self):
        s = AppSettings()
        assert s.connectivity_url == "https://github.com"

    def test_connectivity_timeout_default(self):
        s = AppSettings()
        assert s.connectivity_timeout == 2


class TestSettingsStoreLoad:
    def test_file_missing_creates_with_defaults(
        self, store: SettingsStore, tmp_settings_file: Path
    ):
        result = store.load()
        assert result.validate_db_urls is False
        assert result.url_validation_timeout == 5
        assert tmp_settings_file.exists()

    def test_file_valid_json(self, store: SettingsStore, tmp_settings_file: Path):
        tmp_settings_file.write_text(json.dumps({
            "validate_db_urls": True,
            "url_validation_timeout": 10,
        }))
        result = store.load()
        assert result.validate_db_urls is True
        assert result.url_validation_timeout == 10

    def test_file_corrupt_json(self, store: SettingsStore, tmp_settings_file: Path):
        tmp_settings_file.write_text("not json {{{")
        result = store.load()
        assert result.validate_db_urls is False
        assert result.url_validation_timeout == 5

    def test_file_null_int_falls_back_to_defaults(
        self, store: SettingsStore, tmp_settings_file: Path
    ):
        tmp_settings_file.write_text(json.dumps({"llm_resolver_max_tool_rounds": None}))
        result = store.load()
        assert result.llm_resolver_max_tool_rounds == 3


def test_corrupt_settings_warning_does_not_leak_values(
    store: SettingsStore, tmp_settings_file: Path, caplog
) -> None:
    tmp_settings_file.write_text('{"llm_resolver_api_key": "SECRET123"')
    with caplog.at_level(logging.WARNING, logger="purl_resolver.settings_store"):
        store.load()
    assert "SECRET123" not in caplog.text


def test_validation_error_warning_does_not_leak_values(
    store: SettingsStore, tmp_settings_file: Path, caplog
) -> None:
    tmp_settings_file.write_text('{"llm_resolver_api_key": {"x": "SECRET123"}}')
    with caplog.at_level(logging.WARNING, logger="purl_resolver.settings_store"):
        store.load()
    assert "SECRET123" not in caplog.text


class TestSettingsStoreSave:
    def test_save_and_load_roundtrip(self, store: SettingsStore):
        original = AppSettings(validate_db_urls=True, url_validation_timeout=15)
        store.save(original)
        loaded = store.load()
        assert loaded.validate_db_urls is True
        assert loaded.url_validation_timeout == 15

    def test_save_creates_parent_dirs(self, tmp_path: Path):
        nested = tmp_path / "sub" / "dir" / "settings.json"
        store = SettingsStore(path=nested)
        store.save(AppSettings())
        assert nested.exists()


class TestLibrariesIoSettings:
    def test_default_librariesio_disabled(self, tmp_path: Path) -> None:
        store = SettingsStore(path=tmp_path / "settings.json")
        settings = store.load()
        assert settings.librariesio_enabled is False
        assert settings.librariesio_api_key is None

    def test_save_and_load_librariesio_settings(self, tmp_path: Path) -> None:
        store = SettingsStore(path=tmp_path / "settings.json")
        settings = store.load()
        updated = settings.model_copy(update={
            "librariesio_enabled": True,
            "librariesio_api_key": "test_key_123",
        })
        store.save(updated)

        loaded = store.load()
        assert loaded.librariesio_enabled is True
        assert loaded.librariesio_api_key == "test_key_123"

    def test_clear_librariesio_key(self, tmp_path: Path) -> None:
        store = SettingsStore(path=tmp_path / "settings.json")
        settings = store.load()
        with_key = settings.model_copy(update={"librariesio_api_key": "key"})
        store.save(with_key)

        loaded = store.load()
        cleared = loaded.model_copy(update={"librariesio_api_key": None})
        store.save(cleared)

        final = store.load()
        assert final.librariesio_api_key is None


class TestEcosystemsSettings:
    def test_default_ecosystems_max_requests_per_second(self) -> None:
        s = AppSettings()
        assert s.ecosystems_max_requests_per_second == 2.0

    def test_save_and_load_ecosystems_rate(self, tmp_path: Path) -> None:
        store = SettingsStore(path=tmp_path / "settings.json")
        settings = store.load()
        updated = settings.model_copy(update={"ecosystems_max_requests_per_second": 5.0})
        store.save(updated)

        loaded = store.load()
        assert loaded.ecosystems_max_requests_per_second == 5.0


class TestApkSettings:
    def test_default_enabled(self) -> None:
        settings = AppSettings()
        assert settings.apk_resolver_enabled is True

    def test_save_and_load(self, tmp_path: Path) -> None:
        store = SettingsStore(path=tmp_path / "settings.json")
        app_settings = AppSettings(apk_resolver_enabled=False)
        store.save(app_settings)
        loaded = store.load()
        assert loaded.apk_resolver_enabled is False


class TestDepsdevSettings:
    def test_default_enabled(self) -> None:
        settings = AppSettings()
        assert settings.depsdev_enabled is True

    def test_save_and_load(self, tmp_path: Path) -> None:
        store = SettingsStore(path=tmp_path / "settings.json")
        app_settings = AppSettings(depsdev_enabled=False)
        store.save(app_settings)
        loaded = store.load()
        assert loaded.depsdev_enabled is False


class TestLlmResolverSettings:
    def test_defaults(self) -> None:
        settings = AppSettings()
        assert settings.llm_resolver_enabled is False
        assert settings.llm_resolver_base_url is None
        assert settings.llm_resolver_api_key is None
        assert settings.llm_resolver_model is None
        assert settings.llm_resolver_attempts_count == 2
        assert settings.llm_resolver_timeout == 60.0

    def test_save_and_load_roundtrip(self, tmp_path: Path) -> None:
        store = SettingsStore(path=tmp_path / "settings.json")
        settings = store.load()
        updated = settings.model_copy(update={
            "llm_resolver_enabled": True,
            "llm_resolver_base_url": "https://api.deepseek.com",
            "llm_resolver_api_key": "sk-test",
            "llm_resolver_model": "deepseek-v4-flash",
            "llm_resolver_attempts_count": 3,
            "llm_resolver_timeout": 120.0,
        })
        store.save(updated)

        loaded = store.load()
        assert loaded.llm_resolver_enabled is True
        assert loaded.llm_resolver_base_url == "https://api.deepseek.com"
        assert loaded.llm_resolver_api_key == "sk-test"
        assert loaded.llm_resolver_model == "deepseek-v4-flash"
        assert loaded.llm_resolver_attempts_count == 3
        assert loaded.llm_resolver_timeout == 120.0

    def test_attempts_count_must_be_at_least_one(self) -> None:
        with pytest.raises(Exception):
            AppSettings(llm_resolver_attempts_count=0)

    def test_base_url_must_be_http(self) -> None:
        with pytest.raises(Exception):
            AppSettings(llm_resolver_base_url="ftp://example.com")

    def test_timeout_bounds(self) -> None:
        with pytest.raises(Exception):
            AppSettings(llm_resolver_timeout=0)
        with pytest.raises(Exception):
            AppSettings(llm_resolver_timeout=601)

    def test_tls_defaults(self) -> None:
        s = AppSettings()
        assert s.llm_resolver_verify_ssl is True
        assert s.llm_resolver_ca_bundle is None

    def test_tls_roundtrip(self, tmp_path: Path) -> None:
        store = SettingsStore(path=tmp_path / "settings.json")
        settings = store.load()
        updated = settings.model_copy(update={
            "llm_resolver_verify_ssl": False,
            "llm_resolver_ca_bundle": "/etc/ssl/corp-ca.pem",
        })
        store.save(updated)
        loaded = store.load()
        assert loaded.llm_resolver_verify_ssl is False
        assert loaded.llm_resolver_ca_bundle == "/etc/ssl/corp-ca.pem"


def test_max_tool_rounds_default_and_roundtrip(tmp_path):
    from purl_resolver.settings_store import AppSettings, SettingsStore
    store = SettingsStore(tmp_path / "settings.json")
    assert store.load().llm_resolver_max_tool_rounds == 3
    store.save(AppSettings(llm_resolver_max_tool_rounds=5))
    assert SettingsStore(tmp_path / "settings.json").load().llm_resolver_max_tool_rounds == 5


class TestSettingsStoreCache:

    def test_load_returns_cached_value_after_first_read(
        self, store: SettingsStore, tmp_settings_file: Path
    ):
        import json
        tmp_settings_file.write_text(json.dumps({"validate_db_urls": True}))
        first = store.load()
        assert first.validate_db_urls is True

        tmp_settings_file.write_text(json.dumps({"validate_db_urls": False}))
        second = store.load()
        assert second.validate_db_urls is True, "Should return cached value, not re-read file"

    def test_save_invalidates_cache(self, store: SettingsStore, tmp_settings_file: Path):
        import json
        tmp_settings_file.write_text(json.dumps({"validate_db_urls": True}))
        first = store.load()
        assert first.validate_db_urls is True

        store.save(AppSettings(validate_db_urls=False))
        second = store.load()
        assert second.validate_db_urls is False, "Should re-read file after save"
