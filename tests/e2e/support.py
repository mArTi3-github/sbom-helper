from __future__ import annotations

import os

from purl_resolver.config import searxng_settings
from purl_resolver.settings_store import SettingsStore


def _env(name: str) -> str | None:
    value = os.environ.get(name, "").strip()
    return value or None


def ecosystems_api_key() -> str | None:
    return _env("ECOSYSTEMS_API_KEY") or SettingsStore().load().ecosystems_api_key


def deepseek_api_key() -> str | None:
    return _env("DEEPSEEK_API_KEY") or SettingsStore().load().llm_resolver_api_key


def searxng_url() -> str:
    return _env("SEARXNG_URL") or searxng_settings.url


def llm_base_url() -> str | None:
    return _env("LLM_BASE_URL") or SettingsStore().load().llm_resolver_base_url


def llm_model() -> str | None:
    return _env("LLM_MODEL") or SettingsStore().load().llm_resolver_model
