# SBOM Fixer Save Discoverability and `$schema` Sync Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Сделать сохранение настроек «Исправить SBOM» заметным при прокрутке и синхронизировать версию в `$schema` со `specVersion`.

**Architecture:** Backend дополняет существующее правило `set_spec_version` точечной заменой версии в строке `$schema`, не меняя порядок ключей и не создавая поле. Frontend добавляет снимок сохранённых опций, вычисляет `isDirty`, блокирует сохранение до успешной загрузки и без изменений и делает панель сохранения липкой.

**Tech Stack:** Python 3, FastAPI, Pydantic, pytest; Vue 3 `<script setup>`, TypeScript, Pinia, vue-i18n, Vitest.

**Spec:** `docs/superpowers/specs/2026-11-30-sbom-fixer-save-discoverability-and-schema-sync-design.md`

## Global Constraints

- Python запускается только через `.venv`: `.venv/bin/python -m pytest`.
- Backend-проверки: `.venv/bin/python -m pytest -q`; при недоступности внешней сети для e2e — `SKIP_E2E=1 .venv/bin/python -m pytest -q`.
- Frontend-проверки: `npm --prefix frontend run test` и `npm --prefix frontend run build`.
- Все новые пользовательские строки — через i18n в `ru.json` и `en.json`.
- `GET/POST /api/v1/sbom/fix/options`, `SbomFixOptionsStore` и формат `data/sbom_fix_options.json` не меняются.
- `$schema` не добавляется при отсутствии; `http`/`https`, хост, путь и суффикс URL сохраняются.
- `$schema` не добавляется в `ROOT_PRIORITY`; порядок ключей корня не меняется.
- Автосохранения и отдельной кнопки/endpoint'а для списка признаков нет.
- Сохранение запрещено, пока `GET /api/v1/sbom/fix/options` не завершился успехом.
- Пустые строки списка признаков и пустые строки `keep` не считаются изменением.

## Review Focus

- Ошибка загрузки сохранённых опций: кнопка сохранения должна остаться disabled, чтобы не затереть серверные настройки; тест — Task 2, `falls back to defaults with a warning when options fail to load`.
- Правка во время незавершённого сохранения: после ответа статус должен вернуться к «Есть несохранённые изменения», а не «Сохранено»; тест — Task 2, `keeps unsaved status when options change during save`.
- «Вернуть значения по умолчанию»: сброс не должен отправляться автоматически, а при отличии от сохранённых значений — считаться несохранённым; тесты — Task 2, `restores defaults for the licenses card` (несохранённое состояние) и `restores defaults without saving them` (нет автозаписи).
- `$schema` с нестандартным хостом, `https` или query-суффиксом: меняется только версия; тест — Task 1, `test_set_spec_version_preserves_schema_scheme_host_and_suffix`.
- `$schema` отсутствует, не строка или не соответствует шаблону: поле не создаётся и не меняется; тесты — Task 1, `test_set_spec_version_does_not_create_schema`, `test_set_spec_version_leaves_unrecognized_schema`.

---

### Task 1: Синхронизация `$schema` со `specVersion`

**Files:**
- Modify: `src/purl_resolver/sbom/fixer.py:242-244` (блок `set_spec_version` в `_apply_root_rules`), константы около `SPEC_VERSION_PATTERN` (`fixer.py:16-17`).
- Test: `tests/test_sbom_fixer.py` (после `test_set_spec_version_strips_configured_value`, около строк 573-579).

**Interfaces:**
- Consumes: `SbomFixOptions.spec_version: str`, `_rule_enabled("set_spec_version", options)`, `counts["set_spec_version"]`.
- Produces: поведение правила `set_spec_version`; новых публичных функций и типов нет. Модульная константа `SCHEMA_VERSION_PATTERN: re.Pattern[str]` используется только внутри `fixer.py`.

- [ ] **Step 1: Написать падающие backend-тесты**

Добавить в `tests/test_sbom_fixer.py` после `test_set_spec_version_strips_configured_value`:

```python
def test_set_spec_version_updates_http_schema_version():
    data = {
        "bomFormat": "CycloneDX",
        "specVersion": "1.6",
        "$schema": "http://cyclonedx.org/schema/bom-1.6.schema.json",
    }
    result = fix_sbom(data, SbomFixOptions(spec_version="1.7"))
    assert result.fixed_sbom["specVersion"] == "1.7"
    assert result.fixed_sbom["$schema"] == (
        "http://cyclonedx.org/schema/bom-1.7.schema.json"
    )
    assert _stats(result)["set_spec_version"] == 1


def test_set_spec_version_preserves_schema_scheme_host_and_suffix():
    data = {
        "bomFormat": "CycloneDX",
        "specVersion": "1.6",
        "$schema": "https://example.com/schemas/bom-1.6.schema.json?rev=1#frag",
    }
    result = fix_sbom(data, SbomFixOptions(spec_version="1.7"))
    assert result.fixed_sbom["$schema"] == (
        "https://example.com/schemas/bom-1.7.schema.json?rev=1#frag"
    )
    assert _stats(result)["set_spec_version"] == 1


def test_set_spec_version_does_not_create_schema():
    data = {"bomFormat": "CycloneDX", "specVersion": "1.6"}
    result = fix_sbom(data, SbomFixOptions(spec_version="1.7"))
    assert "$schema" not in result.fixed_sbom


@pytest.mark.parametrize("schema", ["custom-schema.json", 123, None])
def test_set_spec_version_leaves_unrecognized_schema(schema):
    data = {
        "bomFormat": "CycloneDX",
        "specVersion": "1.6",
        "$schema": schema,
    }
    result = fix_sbom(data, SbomFixOptions(spec_version="1.7"))
    assert result.fixed_sbom["$schema"] == schema


def test_set_spec_version_disabled_leaves_schema():
    data = {
        "bomFormat": "CycloneDX",
        "specVersion": "1.6",
        "$schema": "http://cyclonedx.org/schema/bom-1.6.schema.json",
    }
    result = fix_sbom(data, SbomFixOptions(set_spec_version=False))
    assert result.fixed_sbom["$schema"] == (
        "http://cyclonedx.org/schema/bom-1.6.schema.json"
    )


def test_set_spec_version_syncs_stale_schema_when_value_matches():
    data = {
        "bomFormat": "CycloneDX",
        "specVersion": "1.7",
        "$schema": "http://cyclonedx.org/schema/bom-1.6.schema.json",
    }
    result = fix_sbom(data, SbomFixOptions(spec_version="1.7"))
    assert result.fixed_sbom["$schema"] == (
        "http://cyclonedx.org/schema/bom-1.7.schema.json"
    )
    assert _stats(result)["set_spec_version"] == 1


def test_set_spec_version_synced_value_and_schema_counts_zero():
    data = {
        "bomFormat": "CycloneDX",
        "specVersion": "1.7",
        "$schema": "http://cyclonedx.org/schema/bom-1.7.schema.json",
    }
    result = fix_sbom(data, SbomFixOptions(reorder=False, spec_version="1.7"))
    assert result.fixed_sbom == data
    assert _stats(result)["set_spec_version"] == 0


def test_set_spec_version_preserves_schema_key_position_without_reorder():
    data = {
        "bomFormat": "CycloneDX",
        "specVersion": "1.6",
        "$schema": "http://cyclonedx.org/schema/bom-1.6.schema.json",
        "version": 1,
    }
    result = fix_sbom(
        data,
        SbomFixOptions(
            reorder=False,
            increment_version=False,
            spec_version="1.7",
        ),
    )
    assert list(result.fixed_sbom) == [
        "bomFormat",
        "specVersion",
        "$schema",
        "version",
    ]
```

- [ ] **Step 2: Запустить тесты и убедиться, что они падают**

Run: `.venv/bin/python -m pytest tests/test_sbom_fixer.py -q -k "schema and spec_version"`
Expected: FAIL на `test_set_spec_version_updates_http_schema_version` и других тестах, где `$schema` остаётся `bom-1.6`.

- [ ] **Step 3: Реализовать синхронизацию**

В `src/purl_resolver/sbom/fixer.py` рядом с `SPEC_VERSION_PATTERN` добавить:

```python
SCHEMA_VERSION_PATTERN = re.compile(r"bom-\d+\.\d+\.schema\.json")
```

Заменить блок `set_spec_version` в `_apply_root_rules` (`fixer.py:242-244`) на:

```python
    if _rule_enabled("set_spec_version", options):
        target = options.spec_version.strip()
        changed = data.get("specVersion") != target
        data["specVersion"] = target

        schema = data.get("$schema")
        if isinstance(schema, str):
            updated_schema = SCHEMA_VERSION_PATTERN.sub(
                f"bom-{target}.schema.json", schema, count=1
            )
            if updated_schema != schema:
                data["$schema"] = updated_schema
                changed = True

        counts["set_spec_version"] = int(changed)
```

`re.sub(..., count=1)` меняет только первое вхождение, сохраняет `http`/`https`, хост, путь, query и fragment. Отсутствующий, `null`, нестроковый и не соответствующий шаблону `$schema` остаётся без изменений.

- [ ] **Step 4: Запустить сфокусированные тесты и убедиться, что они проходят**

Run: `.venv/bin/python -m pytest tests/test_sbom_fixer.py -q -k "schema and spec_version"`
Expected: PASS.

- [ ] **Step 5: Запустить весь backend-набор**

Run: `.venv/bin/python -m pytest -q`
Expected: PASS. Если падают только e2e из-за внешней сети — `SKIP_E2E=1 .venv/bin/python -m pytest -q`.

- [ ] **Step 6: Коммит**

```bash
git add src/purl_resolver/sbom/fixer.py tests/test_sbom_fixer.py
git commit -m "feat(sbom-fix): sync $schema version with specVersion"
```

---

### Task 2: Липкая панель сохранения и состояние несохранённых изменений

**Files:**
- Modify: `frontend/src/views/SbomFixer.vue` (template панели около строк 8-20; состояние и логика около строк 420-800; CSS `.options-toolbar` около строки 900).
- Modify: `frontend/src/i18n/locales/ru.json` (блок `sbomFixer`, рядом с `"saved"` около строки 111).
- Modify: `frontend/src/i18n/locales/en.json` (блок `sbomFixer`, рядом с `"saved"` около строки 111).
- Test: `frontend/src/views/SbomFixer.test.ts`.

**Interfaces:**
- Consumes: `withNormalizedPatterns(): SbomFixOptions`, `applyOptions(next: SbomFixOptions): void`, `saveFixOptions(options: SbomFixOptions)`, `getFixOptions()`.
- Produces: `optionsLoaded: Ref<boolean>`, `savedSnapshot: Ref<string | null>`, `isDirty: ComputedRef<boolean>`, `canSave: ComputedRef<boolean>`; шаблон получает `:disabled="!canSave"` и `aria-live="polite"` у `.save-status`.

- [ ] **Step 1: Написать падающие frontend-тесты**

Добавить в `frontend/src/views/SbomFixer.test.ts` рядом с тестами сохранения (после `saves the current options and shows Saved`):

```ts
  it('keeps save disabled until saved options load', async () => {
    let resolveOptions: (value: { options: SbomFixOptions }) => void = () => {}
    getFixOptionsMock.mockReturnValueOnce(
      new Promise((resolve) => {
        resolveOptions = resolve
      }),
    )
    const wrapper = mountWithI18n(SbomFixer)
    await wrapper.vm.$nextTick()

    const saveButton = () => wrapper.find('.save-settings').element as HTMLButtonElement
    expect(saveButton().disabled).toBe(true)

    resolveOptions({ options: cloneOptions() })
    await flushPromises()
    expect(saveButton().disabled).toBe(true)
  })

  it('enables save and shows unsaved changes after an edit', async () => {
    const wrapper = await mountFixer()
    const saveButton = () => wrapper.find('.save-settings').element as HTMLButtonElement

    expect(saveButton().disabled).toBe(true)
    await wrapper.find(rule('reorder')).setValue(false)
    await flushPromises()

    expect(saveButton().disabled).toBe(false)
    expect(wrapper.find('.save-status').text()).toContain('Unsaved changes')
  })

  it('disables save and shows Saved after a successful save', async () => {
    const wrapper = await mountFixer()
    await wrapper.find(rule('reorder')).setValue(false)
    await wrapper.find('.save-settings').trigger('click')
    await flushPromises()

    const saveButton = wrapper.find('.save-settings').element as HTMLButtonElement
    expect(saveButton.disabled).toBe(true)
    expect(wrapper.find('.save-status').text()).toContain('Saved')
  })

  it('keeps unsaved status when options change during save', async () => {
    let resolveSave: (value: { status: string }) => void = () => {}
    saveFixOptionsMock.mockReturnValueOnce(
      new Promise((resolve) => {
        resolveSave = resolve
      }),
    )
    const wrapper = await mountFixer()
    await wrapper.find(rule('reorder')).setValue(false)
    await wrapper.find('.save-settings').trigger('click')
    await wrapper.vm.$nextTick()

    await wrapper.find(rule('increment_version')).setValue(false)
    resolveSave({ status: 'saved' })
    await flushPromises()

    expect(wrapper.find('.save-status').text()).toContain('Unsaved changes')
    expect((wrapper.find('.save-settings').element as HTMLButtonElement).disabled).toBe(false)
  })
```

В существующем тесте `falls back to defaults with a warning when options fail to load` добавить после проверки предупреждения:

```ts
    expect((wrapper.find('.save-settings').element as HTMLButtonElement).disabled).toBe(true)
    await wrapper.find(rule('reorder')).setValue(false)
    expect((wrapper.find('.save-settings').element as HTMLButtonElement).disabled).toBe(true)
```

- [ ] **Step 2: Обновить существующие тесты под запрет сохранения без изменений**

Внести изменения в перечисленные тесты, чтобы перед первым нажатием `.save-settings` было реальное изменение:

- `saves the three leaf removal flags as disabled by default`: перед сохранением добавить `await wrapper.find(rule('reorder')).setValue(false)`.
- `saves the licenses block loaded from the server`: перед сохранением добавить `await wrapper.find(rule('licenses.add_proprietary')).setValue(true)`.
- `drops patterns with an empty pattern during normalization`: перед сохранением добавить `await wrapper.find(rule('licenses.filter_non_proprietary')).setValue(true)`.
- `saves normalized non-empty patterns`: перед сохранением добавить `await wrapper.find(rule('licenses.filter_non_proprietary')).setValue(true)`.
- `clears the Saved status when options change or a new file is selected`: перед первым сохранением добавить `await wrapper.find(rule('reorder')).setValue(false)`; после первого сохранения переключить `reorder` обратно в `true` для проверки несохранённого состояния. Существующую проверку после `selectFile` не менять.
- `shows a save failure in save-status, not in the error block`: перед сохранением добавить `await wrapper.find(rule('reorder')).setValue(false)`; после проверки ошибки добавить `expect((wrapper.find('.save-settings').element as HTMLButtonElement).disabled).toBe(false)`.
- `shows a network save failure in save-status`: перед сохранением добавить `await wrapper.find(rule('reorder')).setValue(false)`; после проверки ошибки добавить `expect((wrapper.find('.save-settings').element as HTMLButtonElement).disabled).toBe(false)`.
- `normalizes provided_by rows and drops incomplete ones`: перед сохранением добавить `await wrapper.find(rule('components.add_provided_by')).setValue(false)`.
- `clears the Saved status when a provided_by row changes`: перед первым сохранением добавить `await wrapper.find('[data-provided-by-name]').setValue('Vendor SZI')`; после сохранения изменить значение ещё раз и проверить, что статус больше не содержит `Saved`.
- `restores defaults for the licenses card`: этот тест загружает не-дефолтные лицензии и сбрасывает их. После сброса добавить проверки, что сброшенные значения считаются несохранёнными:

```ts
    expect((wrapper.find('.save-settings').element as HTMLButtonElement).disabled).toBe(false)
    expect(wrapper.find('.save-status').text()).toContain('Unsaved changes')
```

В тесте `restores defaults without saving them` загружаются дефолтные опции, поэтому после сброса текущее состояние совпадает со снимком. Добавить после сброса:

```ts
    expect((wrapper.find('.save-settings').element as HTMLButtonElement).disabled).toBe(true)
    expect(wrapper.find('.save-status').text()).not.toContain('Unsaved changes')
```

- [ ] **Step 3: Запустить тесты и убедиться, что они падают**

Run: `npm --prefix frontend run test -- src/views/SbomFixer.test.ts`
Expected: FAIL на новых тестах: кнопка сохранения не disabled без изменений, текст `Unsaved changes` отсутствует, сохранение при ошибке загрузки доступно.

- [ ] **Step 4: Реализовать состояние и логику сохранения**

В `frontend/src/views/SbomFixer.vue`:

1. Заменить `let changedWhileSaving = false` на состояние загрузки и снимка:

```ts
const optionsLoaded = ref(false)
const savedSnapshot = ref<string | null>(null)
```

2. После `withNormalizedPatterns()` добавить:

```ts
function optionsSnapshot(): string {
  return JSON.stringify(withNormalizedPatterns())
}

const isDirty = computed(
  () =>
    optionsLoaded.value &&
    savedSnapshot.value !== null &&
    optionsSnapshot() !== savedSnapshot.value,
)

const canSave = computed(
  () => optionsLoaded.value && isDirty.value && saveStatus.value !== 'saving',
)
```

3. Заменить три `watch(...)` так, чтобы они не использовали `changedWhileSaving`:

```ts
function resetSaveStatus(): void {
  if (saveStatus.value !== 'saving') {
    saveStatus.value = 'idle'
    saveError.value = null
  }
}

watch(options, resetSaveStatus, { deep: true })
watch(patternRows, resetSaveStatus, { deep: true })
watch(
  providedByRows,
  (rows) => {
    options.components.provided_by_patterns = rows.map((row) => ({ ...row }))
    resetSaveStatus()
  },
  { deep: true },
)
```

4. Заменить `handleSave()`:

```ts
async function handleSave(): Promise<void> {
  if (!canSave.value) return
  const payload = withNormalizedPatterns()
  saveStatus.value = 'saving'
  saveError.value = null
  try {
    await saveFixOptions(payload)
    savedSnapshot.value = JSON.stringify(payload)
    saveStatus.value = isDirty.value ? 'idle' : 'saved'
  } catch (e: unknown) {
    saveError.value = describeError(e)
    saveStatus.value = 'error'
  }
}
```

5. В `onMounted` в ветке успешной загрузки после `applyOptions(...)` добавить:

```ts
    optionsLoaded.value = true
    savedSnapshot.value = optionsSnapshot()
```

В ветке ошибки `optionsLoaded` остаётся `false`, `optionsWarning` уже выставляется существующим кодом.

6. В шаблоне панели заменить кнопку и статус:

```html
        <button
          class="btn btn-primary save-settings"
          :disabled="!canSave"
          @click="handleSave"
        >
          {{ t('sbomFixer.saveSettings') }}
        </button>
        <span
          :class="[
            'save-status',
            {
              'save-status-saved': saveStatus === 'saved' && !isDirty,
              'save-status-error': saveStatus === 'error',
            },
          ]"
          aria-live="polite"
        >
          <template v-if="saveStatus === 'error'">{{ saveError }}</template>
          <template v-else-if="isDirty">{{ t('sbomFixer.unsavedChanges') }}</template>
          <template v-else-if="saveStatus === 'saved'">{{ t('sbomFixer.saved') }}</template>
        </span>
```

7. Добавить i18n-ключ `unsavedChanges` в оба файла рядом с `"saved"`:

`frontend/src/i18n/locales/ru.json`:

```json
    "unsavedChanges": "Есть несохранённые изменения",
```

`frontend/src/i18n/locales/en.json`:

```json
    "unsavedChanges": "Unsaved changes",
```

- [ ] **Step 5: Сделать панель липкой**

В scoped-стилях `SbomFixer.vue` в правило `.options-toolbar` добавить:

```css
  position: sticky;
  top: 0;
  z-index: 10;
  background: var(--color-body-bg);
  padding: 0.75rem 0;
  border-bottom: 1px solid var(--color-card-border);
```

Существующие `display`, `gap`, `align-items`, `flex-wrap` и `margin-bottom` сохранить. Панель остаётся внутри `.options-panel` и перестаёт быть липкой после конца панели.

- [ ] **Step 6: Запустить frontend-тесты**

Run: `npm --prefix frontend run test -- src/views/SbomFixer.test.ts`
Expected: PASS.

- [ ] **Step 7: Запустить весь frontend-набор и сборку**

Run: `npm --prefix frontend run test`
Expected: PASS.

Run: `npm --prefix frontend run build`
Expected: PASS, CSS собирается без ошибок.

- [ ] **Step 8: Коммит**

```bash
git add frontend/src/views/SbomFixer.vue frontend/src/views/SbomFixer.test.ts frontend/src/i18n/locales/ru.json frontend/src/i18n/locales/en.json
git commit -m "feat(sbom-fix): keep save settings visible and track unsaved changes"
```

---

### Task 3: Обновление project specs

**Files:**
- Modify: `specs/domains/sbom-fixing.md` (таблица правил, раздел про `set_spec_version`, инварианты).
- Modify: `specs/domains/web-ui.md` (раздел про страницу `/fix-sbom`).
- Verify: `specs/contracts/api-contract.md` не меняется.

**Interfaces:**
- Consumes: поведение из Task 1 и Task 2.
- Produces: актуальные specs; кода и API не меняет.

- [ ] **Step 1: Обновить `specs/domains/sbom-fixing.md`**

В таблице правил у строки 2 `set_spec_version` изменить описание на:

> Set `specVersion` to trimmed `spec_version` (add if absent) and, when `$schema` is a string containing `bom-X.Y.schema.json`, replace the version in that substring with the target version; count 1 if `specVersion` changed/added or `$schema` changed, else 0.

В разделе с подробностями правила добавить абзац:

> `$schema` synchronization is textual and local: only the first `bom-X.Y.schema.json` substring is replaced, while the URL scheme, host, path, query, and fragment are preserved. A missing, `null`, non-string, or non-matching `$schema` is left untouched and is never created. `$schema` is not added to the root reorder priority, so its key position does not change.

В список инвариантов добавить:

- `set_spec_version` updates the version segment of an existing `bom-X.Y.schema.json` `$schema` value and never creates or reorders `$schema`.
- A `$schema` value that does not contain `bom-X.Y.schema.json` is not a rule error and is left unchanged.

- [ ] **Step 2: Обновить `specs/domains/web-ui.md`**

В разделе про страницу «Исправить SBOM» добавить пункты:

- The options toolbar is sticky at the top of the viewport while the options panel scrolls, so «Сохранить настройки» remains visible above every card.
- The toolbar shows «Есть несохранённые изменения» when the current normalized options differ from the last loaded or saved snapshot, and «Сохранено» after a successful save when no further edits occurred.
- «Сохранить настройки» is disabled until the saved options have loaded successfully, while a save request is in flight, and when there are no changes. A failed options load keeps the button disabled even after edits, so the server's saved settings cannot be overwritten by built-in defaults.
- «Вернуть значения по умолчанию» does not update the saved snapshot; the restored values remain unsaved until the user saves them.
- Saving while the user edits again leaves the toolbar in the unsaved state; it does not report «Сохранено» for edits made after the request payload was captured.

- [ ] **Step 3: Проверить, что API-контракт не изменился**

Run: `git diff -- specs/contracts/api-contract.md`
Expected: пустой вывод. Если файл изменился, откатить изменения: контракт `GET/POST /api/v1/sbom/fix/options` и формат опций прежние.

- [ ] **Step 4: Проверить формат документов**

Run: `git diff --check`
Expected: нет вывода (нет пробелов в конце строк и конфликтных маркеров).

- [ ] **Step 5: Коммит**

```bash
git add specs/domains/sbom-fixing.md specs/domains/web-ui.md
git commit -m "docs: document sbom fixer save state and schema sync"
```

---

## Self-Review

- Spec coverage: оба запроса покрыты Task 1 и Task 2; обновление specs — Task 3; frontend- и backend-тесты перечислены в соответствующих задачах.
- Step scan: каждый шаг содержит конкретный файл, команду или фрагмент; открытых «сделать хорошо» нет.
- Type consistency: `optionsLoaded`, `savedSnapshot`, `isDirty`, `canSave`, `optionsSnapshot`, `resetSaveStatus` используются одинаково во всех шагах Task 2.
- Review Focus: пять рисков закреплены тестами в Task 1 и Task 2.
- Proportion: план короче design-документа по объёму кода; тела функций приведены только там, где алгоритм неочевиден.
