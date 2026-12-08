# Удаление интеграции с libraries.io — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Полностью удалить отключённую интеграцию libraries.io из sbom-helper, сохранив исторические данные БД, и выпустить версию `2.0.0`.

**Architecture:** Удаляем резолвер и его регистрацию в цепочке, затем вычищаем `librariesio_enabled`/`librariesio_api_key` из backend- и frontend-контракта настроек, тестов, UI, i18n и актуальных спецификаций. Исторические ADR и документы прошлых сессий не переписываются; новое решение фиксируется ADR-0012. База данных не мигрируется.

**Tech Stack:** Python 3.11, FastAPI, Pydantic v2, pytest; Vue 3, Pinia, TypeScript, Vitest; OpenAPI-снимок `specs/contracts/openapi.json`; shell-скрипт `scripts/bump-version.sh`.

**Spec:** `docs/superpowers/specs/2026-12-08-remove-librariesio-design.md`

## Global Constraints

- Python 3.11+, `from __future__ import annotations`, ruff, строки ≤ 100.
- Backend-тесты запускаются только через `.venv/bin/python -m pytest`.
- Быстрый прогон — без e2e; финальный — `.venv/bin/python -m pytest -q --run-e2e`.
- `specs/contracts/openapi.json` генерируется `scripts/generate_openapi.py`, вручную не редактируется.
- Версия проекта: источник истины `pyproject.toml`, синхронизация `frontend/package.json` через `scripts/bump-version.sh major`.
- Исторические записи БД с `resolver = "libraries.io"` не удаляются и не переименовываются.
- `docs/superpowers/specs|plans/2026-06-05-*` и ADR-0006/0007/0008 не изменяются.
- Спецификации обновляются в том же коммите, что и соответствующий код.

## Review Focus

1. Старый `data/settings.json` содержит `librariesio_enabled`/`librariesio_api_key` — приложение должно загрузиться и проигнорировать их, а не упасть на валидации.
2. Старый клиент отправляет `librariesio_*` в `PATCH /api/v1/settings` — ответ должен быть `200` с игнорированием полей, не `422` и не `500`.
3. На старте в настройках остались `librariesio_enabled=true` и ключ — в цепочке резолверов не должно появиться `libraries.io`.
4. В БД есть исторические строки с `resolver = "libraries.io"` — `list_resolvers()` и фильтр в Database Admin должны продолжать работать.
5. Frontend и backend должны остаться согласованными: после удаления полей из `SettingsResponse`/`SettingsUpdate` frontend не должен читать или отправлять `librariesio_*`, а `npm run build` должен проходить.

---

### Task 1: Удалить резолвер из цепочки и зафиксировать исторические данные

**Files:**
- Delete: `src/purl_resolver/resolver/librariesio.py`
- Modify: `src/purl_resolver/resolver/factory.py`
- Delete: `tests/test_librariesio_resolver.py`
- Delete: `tests/test_librariesio_integration.py`
- Modify: `tests/test_depsdev_resolver.py`
- Modify: `tests/test_main.py`
- Modify: `tests/test_storage.py`
- Modify: `specs/domains/purl-resolution.md`
- Modify: `specs/architecture/layers.md`
- Create: `specs/decisions/0012-remove-librariesio-resolver.md`
- Modify: `specs/decisions/README.md`

**Interfaces:**
- Consumes: `build_resolvers(settings: Settings, app_settings: AppSettings, searxng_url: str = "http://searxng:8080") -> list[Resolver]` из `src/purl_resolver/resolver/factory.py`.
- Produces: цепочка без `LibrariesIoResolver`; имена резолверов для всех настроек — `purl2repo`, `depsdev`, `ecosyste.ms`, `apk`, `llm`.

- [ ] **Step 1: Обновить тесты цепочки и исторических данных (сначала падающие)**

  В `tests/test_depsdev_resolver.py` в `TestFactory`:
  - в `test_depsdev_is_second_in_chain` и `test_depsdev_not_added_when_disabled` удалить аргументы `librariesio_enabled=False`;
  - в `test_chain_order_with_all_resolvers` оставить legacy-аргументы, чтобы зафиксировать, что они больше не включают резолвер:

```python
        app_settings = AppSettings(
            ecosystems_enabled=True,
            librariesio_enabled=True,
            librariesio_api_key="legacy-key",
            apk_resolver_enabled=True,
            llm_resolver_enabled=True,
            llm_resolver_base_url="https://api.example.com",
            llm_resolver_api_key="key",
            llm_resolver_model="model",
        )
        resolvers = build_resolvers(Settings(), app_settings)
        names = [r.name for r in resolvers]
        assert names == ["purl2repo", "depsdev", "ecosyste.ms", "apk", "llm"]
```

  В `tests/test_storage.py` добавить в `TestInMemoryCache`:

```python
    @pytest.mark.asyncio
    async def test_historical_librariesio_resolver_value_remains_listable(
        self, storage: InMemoryCache
    ) -> None:
        response = ResolveResponse(
            purl="pkg:pypi/legacy",
            repository_url="https://example.com/legacy",
            resolver="libraries.io",
        )
        await storage.store(response)
        assert await storage.list_resolvers() == ["libraries.io"]
```

  В `tests/test_main.py` удалить импорт `MagicMock`, импорты `Purl2RepoResolver` и `AppSettings`, а также весь класс `TestResolverRegistration` (три теста про libraries.io).

- [ ] **Step 2: Запустить тесты и убедиться, что тест цепочки падает**

  Run:
  ```bash
  .venv/bin/python -m pytest tests/test_depsdev_resolver.py::TestFactory::test_chain_order_with_all_resolvers tests/test_main.py tests/test_storage.py -q
  ```
  Expected: `test_chain_order_with_all_resolvers` FAIL — в списке присутствует `libraries.io`; остальные PASS.

- [ ] **Step 3: Удалить реализацию и регистрацию**

  - Удалить `src/purl_resolver/resolver/librariesio.py`.
  - В `src/purl_resolver/resolver/factory.py` удалить строку `from .librariesio import LibrariesIoResolver` и блок:
    ```python
    if app_settings.librariesio_enabled and app_settings.librariesio_api_key:
        resolvers.append(
            LibrariesIoResolver(api_key=app_settings.librariesio_api_key, retry_config=retry_config)
        )
    ```
  - Удалить `tests/test_librariesio_resolver.py` и `tests/test_librariesio_integration.py`.

- [ ] **Step 4: Запустить тесты и убедиться, что они проходят**

  Run:
  ```bash
  .venv/bin/python -m pytest tests/test_depsdev_resolver.py tests/test_main.py tests/test_storage.py -q
  ```
  Expected: PASS.

- [ ] **Step 5: Обновить актуальные спецификации и добавить ADR**

  - `specs/domains/purl-resolution.md`:
    - цепочка: `purl2repo → deps.dev → ecosyste.ms → apk → llm`;
    - удалить bullet про `src/purl_resolver/resolver/librariesio.py`;
    - в списке модулей и factory убрать `LibrariesIoResolver`;
    - в перечне resolver-значений убрать `"libraries.io"` и добавить предложение: «Исторические записи БД могут сохранять `resolver = "libraries.io"`; новые записи с этим значением не создаются.»
  - `specs/architecture/layers.md`: убрать `LibrariesIoResolver` из схемы, раздела Resolver Layer, описания `factory.py`, примеров `resolver.name`; обновить diagram-подписи с `libraries.io` на нейтральные.
  - Создать `specs/decisions/0012-remove-librariesio-resolver.md` по шаблону ADR:
    - Context: API libraries.io отключён 30 ноября, ключи не работают, резолвер не может приносить пользу;
    - Decision: удалить `LibrariesIoResolver`, его регистрацию, настройки, UI, тесты и актуальные spec-упоминания; исторические записи БД и старые ADR/документы не трогать;
    - Rationale: мёртвая внешняя зависимость и технический долг, удаление безопасно из-за Pydantic extra-ignore;
    - Consequences: цепочка короче, поля контракта удалены (major), исторические строки сохраняют атрибуцию.
  - `specs/decisions/README.md`: добавить `0012` в таблицу текущих решений и строку в раздел об изменении состава цепочки: «ADR-0012 removed `libraries.io` from the chain without superseding ADR-0006/0007/0008; their core decisions remain valid.»

- [ ] **Step 6: Проверить спецификации и закоммитить**

  Run:
  ```bash
  .venv/bin/python scripts/check_specs.py
  git add src/purl_resolver/resolver/factory.py src/purl_resolver/resolver/librariesio.py tests/test_depsdev_resolver.py tests/test_main.py tests/test_storage.py tests/test_librariesio_resolver.py tests/test_librariesio_integration.py specs/domains/purl-resolution.md specs/architecture/layers.md specs/decisions/0012-remove-librariesio-resolver.md specs/decisions/README.md
  git commit -m "refactor: remove libraries.io resolver from the chain"
  ```
  Expected: `OpenAPI snapshot is up to date`; коммит создан.

---

### Task 2: Удалить поля libraries.io из backend-контракта настроек

**Files:**
- Modify: `src/purl_resolver/settings_store.py`
- Modify: `src/purl_resolver/api_schemas.py`
- Modify: `src/purl_resolver/routes/settings.py`
- Modify: `src/purl_resolver/main.py`
- Modify: `tests/test_settings_store.py`
- Modify: `tests/test_api.py`
- Modify: `tests/test_depsdev_resolver.py`
- Modify: `tests/test_apk_resolver.py`
- Modify: `tests/test_llm_resolver.py`
- Modify: `specs/contracts/api-behavior.md`
- Modify: `specs/domains/purl-resolution.md`
- Modify: `specs/architecture/layers.md`
- Regenerate: `specs/contracts/openapi.json`

**Interfaces:**
- Consumes: `AppSettings` из `src/purl_resolver/settings_store.py`; `SettingsResponse` и `TokenSet` из `src/purl_resolver/api_schemas.py`.
- Produces: `AppSettings` без `librariesio_enabled`/`librariesio_api_key`; `GET/PATCH /api/v1/settings` без этих полей; `TokenSet` только с `ecosystems_api_key` и `llm_resolver_api_key`.

- [ ] **Step 1: Написать падающие тесты на удалённые поля и legacy-совместимость**

  В `tests/test_settings_store.py` заменить класс `TestLibrariesIoSettings` на:

```python
class TestRemovedLibrariesioSettings:
    def test_app_settings_has_no_librariesio_fields(self) -> None:
        s = AppSettings()
        assert not hasattr(s, "librariesio_enabled")
        assert not hasattr(s, "librariesio_api_key")

    def test_legacy_librariesio_fields_are_ignored_on_load(
        self, store: SettingsStore, tmp_settings_file: Path
    ) -> None:
        tmp_settings_file.write_text(json.dumps({
            "librariesio_enabled": True,
            "librariesio_api_key": "legacy-key",
            "batch_max_items": 7,
        }))
        loaded = store.load()
        assert not hasattr(loaded, "librariesio_enabled")
        assert not hasattr(loaded, "librariesio_api_key")
        assert loaded.batch_max_items == 7
```

  В `tests/test_api.py`:
  - удалить пять libraries.io-тестов из `TestLibrariesIoSettings`: `test_get_settings_includes_librariesio`, `test_patch_settings_enable_librariesio`, `test_patch_settings_with_valid_librariesio_key`, `test_patch_settings_with_invalid_librariesio_key`, `test_patch_settings_clear_librariesio_key`;
  - переименовать оставшийся класс в `TestSettingsBatchAndLogging` (в нём остаются `batch_max_items` и `log_level` тесты);
  - добавить новый класс:

```python
class TestRemovedLibrariesioSettings:
    def test_get_settings_omits_librariesio_fields(self, client: TestClient) -> None:
        data = client.get("/api/v1/settings").json()
        assert "librariesio_enabled" not in data
        assert "librariesio_api_key" not in data["token_set"]

    def test_patch_settings_ignores_legacy_librariesio_field(
        self, client: TestClient, tmp_path: Path
    ) -> None:
        client.app.state.settings_store = SettingsStore(path=tmp_path / "settings.json")
        response = client.patch("/api/v1/settings", json={"librariesio_enabled": True})
        assert response.status_code == 200
        data = response.json()
        assert "librariesio_enabled" not in data
        assert "librariesio_api_key" not in data["token_set"]
```

  - в `TestResolverChainRebuild` удалить `"librariesio_enabled": False` из двух payload'ов (строки около 428 и 470);
  - проверить, что других `librariesio` в `tests/test_api.py` не осталось.

  В `tests/test_depsdev_resolver.py` в `test_chain_order_with_all_resolvers` удалить `librariesio_enabled=True` и `librariesio_api_key="legacy-key"`.
  В `tests/test_apk_resolver.py` и `tests/test_llm_resolver.py` удалить все аргументы `librariesio_enabled=False`.

- [ ] **Step 2: Запустить тесты и убедиться, что они падают**

  Run:
  ```bash
  .venv/bin/python -m pytest tests/test_settings_store.py::TestRemovedLibrariesioSettings tests/test_api.py::TestRemovedLibrariesioSettings tests/test_api.py::TestSettingsBatchAndLogging -q
  ```
  Expected: FAIL — `AppSettings` всё ещё имеет `librariesio_*`, `GET` возвращает поля, `PATCH` возвращает `librariesio_enabled`.

- [ ] **Step 3: Удалить поля и валидацию из backend**

  - `src/purl_resolver/settings_store.py`: удалить `librariesio_enabled: bool = False` и `librariesio_api_key: str | None = None`.
  - `src/purl_resolver/api_schemas.py`: удалить `librariesio_api_key` из `TokenSet` и `librariesio_enabled` из `SettingsResponse`.
  - `src/purl_resolver/routes/settings.py`:
    - удалить `import httpx` (использовался только валидацией ключа);
    - удалить функцию `validate_librariesio_key()`;
    - удалить `librariesio_enabled` и `librariesio_api_key` из `SettingsUpdate`;
    - удалить эти поля из ответов `GET` и `PATCH` и из обоих `token_set`;
    - удалить блок `if "librariesio_api_key" in update_data: ...`.
  - `src/purl_resolver/main.py`: заменить строку лога на
    `"Feature flags: ecosystems=%s depsdev=%s apk=%s llm=%s"` и удалить аргумент `app_settings.librariesio_enabled`.

- [ ] **Step 4: Запустить затронутые тесты и убедиться, что они проходят**

  Run:
  ```bash
  .venv/bin/python -m pytest tests/test_settings_store.py tests/test_api.py tests/test_depsdev_resolver.py tests/test_apk_resolver.py tests/test_llm_resolver.py -q
  ```
  Expected: PASS.

- [ ] **Step 5: Обновить спецификации и перегенерировать OpenAPI**

  - `specs/contracts/api-behavior.md`: удалить предложение про невалидный libraries.io key; добавить: «Unknown settings fields, including removed legacy `librariesio_*` fields, are ignored.»
  - `specs/domains/purl-resolution.md`: удалить строки таблицы `librariesio_enabled` и `librariesio_api_key`; в описании `retry_max_attempts` заменить «deps.dev, ecosyste.ms, and libraries.io» на «deps.dev and ecosyste.ms».
  - `specs/architecture/layers.md`: убрать `validate_librariesio_key` из описания API Layer; убрать `librariesio` из перечисления полей Settings Store; обновить factory-описание, если там ещё остался `librariesio_enabled`.
  - Перегенерировать снимок:
    ```bash
    .venv/bin/python scripts/generate_openapi.py
    .venv/bin/python scripts/check_specs.py
    ```
  - Expected: `OpenAPI snapshot is up to date`.

- [ ] **Step 6: Закоммитить**

  ```bash
  git add src/purl_resolver/settings_store.py src/purl_resolver/api_schemas.py src/purl_resolver/routes/settings.py src/purl_resolver/main.py tests/test_settings_store.py tests/test_api.py tests/test_depsdev_resolver.py tests/test_apk_resolver.py tests/test_llm_resolver.py specs/contracts/api-behavior.md specs/domains/purl-resolution.md specs/architecture/layers.md specs/contracts/openapi.json
  git commit -m "feat(api)!: remove libraries.io settings fields"
  ```

---

### Task 3: Удалить libraries.io из frontend и обновить web-ui spec

**Files:**
- Modify: `frontend/src/types/api.ts`
- Modify: `frontend/src/stores/useSettingsStore.ts`
- Modify: `frontend/src/views/Settings.vue`
- Modify: `frontend/src/i18n/locales/en.json`
- Modify: `frontend/src/i18n/locales/ru.json`
- Modify: `frontend/src/views/Settings.test.ts`
- Modify: `frontend/src/views/SbomFixer.test.ts`
- Modify: `frontend/src/views/DatabaseAdmin.test.ts`
- Modify: `specs/domains/web-ui.md`

**Interfaces:**
- Consumes: `SettingsResponse`, `SettingsUpdate`, `SettingsTokenSet` из `frontend/src/types/api.ts` и ответы backend из Task 2.
- Produces: типы и store без `librariesio_*`; Settings без карточки libraries.io; i18n без `settings.librariesio`.

- [ ] **Step 1: Добавить падающий UI-тест**

  В `frontend/src/views/Settings.test.ts` внутри `describe('Settings.vue', ...)` добавить:

```ts
  it('does not render the libraries.io resolver card', async () => {
    const wrapper = mountSettings()
    await flushPromises()
    expect(wrapper.text().toLowerCase()).not.toContain('libraries.io')
  })
```

  В этом же файле обновить существующий тест `renders the loaded settings`: после удаления карточки останется два password-поля, поэтому `expect(wrapper.findAll('input[type="password"]').length).toBe(3)` заменить на `.toBe(2)`.

- [ ] **Step 2: Запустить тест и убедиться, что он падает**

  Run:
  ```bash
  npm --prefix frontend run test -- src/views/Settings.test.ts
  ```
  Expected: FAIL — карточка libraries.io ещё рендерится.

- [ ] **Step 3: Удалить frontend-поля, карточку и i18n-ключи**

  - `frontend/src/types/api.ts`: удалить `librariesio_api_key` из `SettingsTokenSet`, `librariesio_enabled` из `SettingsResponse`, `librariesio_enabled?` и `librariesio_api_key?` из `SettingsUpdate`.
  - `frontend/src/stores/useSettingsStore.ts`: удалить `librariesioEnabled`, `librariesioKey`, `librariesio_api_key` из `tokenSet` и `hasAnyToken`, присваивание в `load()`, сброс в `save()`, `'librariesio_api_key'` из объединения `clearToken()` и из возвращаемого объекта.
  - `frontend/src/views/Settings.vue`:
    - удалить весь `<div class="card">` с `t('settings.librariesio.title')` (строки около 174–207);
    - удалить `librariesioEnabled` из destructuring `storeToRefs`;
    - удалить `const librariesioKeyInput`;
    - удалить сброс `if ('librariesio_api_key' in partial) ...`;
    - удалить `onLibrariesIoKeyBlur()` и `clearLibrariesIoKey()`.
  - `frontend/src/i18n/locales/en.json` и `ru.json`: удалить блок `settings.librariesio`; в `settings.resolverBehaviour.maxRetriesDesc` заменить упоминание libraries.io на `deps.dev and ecosyste.ms` / `deps.dev и ecosyste.ms`.
  - `frontend/src/views/Settings.test.ts` и `frontend/src/views/SbomFixer.test.ts`: удалить `librariesio_enabled: false` и `librariesio_api_key: false` из фикстур.
  - `frontend/src/views/DatabaseAdmin.test.ts`: в двух местах заменить мок `['purl2repo', 'import-csv', 'libraries.io']` на `['purl2repo', 'import-csv', 'ecosyste.ms']`; в ожидании заменить `'libraries.io'` на `'ecosyste.ms'`.

- [ ] **Step 4: Запустить frontend-тесты и сборку**

  Run:
  ```bash
  npm --prefix frontend run test
  npm --prefix frontend run build
  ```
  Expected: все тесты PASS, `vue-tsc` и `vite build` завершаются успешно.

- [ ] **Step 5: Обновить `specs/domains/web-ui.md`**

  - В описании `Settings.vue` убрать Libraries.io из перечня карточек.
  - Удалить bullet «Libraries.io Resolver card: enable toggle, API key input, status badge ...».

- [ ] **Step 6: Закоммитить**

  ```bash
  git add frontend/src/types/api.ts frontend/src/stores/useSettingsStore.ts frontend/src/views/Settings.vue frontend/src/i18n/locales/en.json frontend/src/i18n/locales/ru.json frontend/src/views/Settings.test.ts frontend/src/views/SbomFixer.test.ts frontend/src/views/DatabaseAdmin.test.ts specs/domains/web-ui.md
  git commit -m "refactor(ui): remove libraries.io settings card"
  ```

---

### Task 4: Обновить README/CONTEXT, поднять версию и выполнить финальную проверку

**Files:**
- Modify: `README.md`
- Modify: `CONTEXT.md`
- Modify: `pyproject.toml`
- Modify: `frontend/package.json`

**Interfaces:**
- Consumes: всё, что сделано в Task 1–3.
- Produces: документация без libraries.io; версия `2.0.0`; подтверждённый полный прогон.

- [ ] **Step 1: Обновить README и CONTEXT**

  - `README.md`:
    - удалить bullet `libraries.io` из списка резолверов;
    - удалить колонку `libraries.io` из таблицы `Supported PURL Types` (заголовок, разделитель и каждую строку; заодно убедиться, что число колонок совпадает);
    - удалить note `libraries.io is optional ...`;
    - удалить строку `Enable libraries.io resolver + API key` из таблицы Settings.
  - `CONTEXT.md`:
    - в описании fallback-резолверов оставить только ecosyste.ms;
    - удалить термин `LibrariesIoResolver` и его описание;
    - обновить цепочку на `Purl2RepoResolver → EcosystemsResolver` (и далее по текущему описанию), без libraries.io.

- [ ] **Step 2: Поднять major-версию**

  Run:
  ```bash
  scripts/bump-version.sh major
  ```
  Expected: `pyproject.toml` и `frontend/package.json` содержат `2.0.0`.

- [ ] **Step 3: Проверить остаточные упоминания**

  Run:
  ```bash
  grep -rIn -i -E "librariesio|libraries\.io|libraries_io" src tests frontend/src specs README.md CONTEXT.md
  ```
  Expected: совпадений в `src`, `frontend/src`, `README.md`, `CONTEXT.md` нет. Допустимые намеренные совпадения:
  - `tests/test_storage.py` — регрессионный тест исторического значения `resolver="libraries.io"`;
  - `specs/domains/purl-resolution.md` — примечание об исторических записях БД;
  - `specs/decisions/0012-remove-librariesio-resolver.md` и `specs/decisions/README.md` — описание удалённого решения.
  Любые другие совпадения в `tests/` или `specs/` считать ошибкой и устранить.

- [ ] **Step 4: Выполнить полный набор проверок**

  Run:
  ```bash
  .venv/bin/python -m pytest -q
  npm --prefix frontend run test
  npm --prefix frontend run build
  .venv/bin/python scripts/check_specs.py
  .venv/bin/python -m ruff check src tests
  ```
  Expected: backend PASS, frontend PASS, build PASS, `OpenAPI snapshot is up to date`, ruff без ошибок.

- [ ] **Step 5: Выполнить финальный e2e-прогон**

  Run:
  ```bash
  .venv/bin/python -m pytest -q --run-e2e
  ```
  Expected: PASS; e2e-skip'ы из-за недоступной сети или Docker допустимы, падений быть не должно.

- [ ] **Step 6: Закоммитить**

  ```bash
  git add README.md CONTEXT.md pyproject.toml frontend/package.json
  git commit -m "docs: drop libraries.io references and bump version to 2.0.0"
  ```

---

## Self-Review

- **Spec coverage:** удаление резолвера — Task 1; удаление полей контракта, legacy-совместимость и OpenAPI — Task 2; frontend/UI/i18n — Task 3; README/CONTEXT/версия/финальные проверки — Task 4. ADR и исторические данные — Task 1. Все пункты design покрыты.
- **Step scan:** каждый шаг даёт одно проверяемое действие; тесты и реализации разнесены; тела новых тестов приведены полностью, удаления перечислены по файлам.
- **Type consistency:** `SettingsResponse`/`SettingsUpdate`/`TokenSet` удаляются согласованно на backend и frontend; `build_resolvers` сохраняет сигнатуру; имя `libraries.io` остаётся только как историческое значение в БД.
- **Review Focus:** legacy JSON и legacy PATCH покрыты в Task 2; отсутствие резолвера при legacy-настройках — в Task 1; исторические строки БД — в Task 1 (`test_storage.py`); согласованность frontend/backend — сборкой в Task 3 и финальной проверкой в Task 4.
- **Proportion:** план описывает решения и проверки, а не переписывает код; самый объёмный блок — Task 2, потому что меняется публичный контракт.
