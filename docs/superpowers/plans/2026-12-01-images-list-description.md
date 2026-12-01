# Images List Description Editing Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Let users fill in and edit a per-image `description` in the "Generate Images List" page, write those values into the downloaded CycloneDX list, and warn about any incomplete image fields.

**Architecture:** The backend converter adds three additive fields per image (`index`, `description`, `missing_description`); the Vue page keeps editable description strings keyed by `index`, derives a live completeness status and warning, and merges trimmed descriptions into `images_list.components[index]` just before download. No new endpoint and no server-side storage.

**Tech Stack:** Python 3.12, FastAPI, pytest; Vue 3 `<script setup>`, TypeScript, Pinia, vue-i18n, Vitest.

**Spec:** `docs/superpowers/specs/2026-12-01-images-list-description-design.md`

## Global Constraints

- Backend commands run in the project virtualenv: `.venv/bin/python -m pytest -q`; if only network e2e tests in `tests/e2e/` fail, rerun with `SKIP_E2E=1`.
- Frontend commands: `npm --prefix frontend run test` and `npm --prefix frontend run build`.
- All new user-visible strings go through i18n in both `frontend/src/i18n/locales/ru.json` and `frontend/src/i18n/locales/en.json`.
- The API change is additive only; existing field names and values must not change.
- A description counts as filled only when `trim()` produces a non-empty string.
- Empty descriptions must be omitted from the downloaded component, not written as `""`.
- The download button is never disabled or blocked by missing fields.
- `duplicates_removed > 0` is not a deficiency and must not trigger the warning.
- One local commit per task; do not push.

## Review Focus

- A description containing only whitespace must count as missing and must not be written to the file. (Task 1 `test_missing_description_for_blank_or_non_string`; Task 2 status test with whitespace.)
- Containers promoted from nested levels must keep their own description and get an `index` matching the final top-level component. (Task 1 `test_index_matches_final_components_after_promotion`.)
- Images without `purl` are not deduplicated; their indices must still align with the downloaded components. (Task 1 `test_index_with_non_deduped_images_without_purl`.)
- Clearing a description must delete the key while leaving every other component field untouched. (Task 4 download tests.)
- `duplicates_removed > 0` alone must not produce a warning. (Task 3 `test_does_not_warn_for_duplicates_alone`.)

---

### Task 1: Backend description fields and component index

**Files:**
- Modify: `src/purl_resolver/sbom/images_list_converter.py`
- Modify: `src/purl_resolver/routes/images_list.py`
- Test: `tests/test_images_list_converter.py`

**Interfaces:**
- Consumes: existing `ImagesListConverter.convert(sbom_data) -> ImagesListConversionResult`; `deduped` is the exact list assigned to `images_list["components"]`.
- Produces: `ImageInfo.index: int`, `ImageInfo.description: str | None`, `ImageInfo.missing_description: bool`; API response `images[]` gains `index`, `description`, `missing_description`.

- [ ] **Step 1: Write the failing converter tests**

Add to `tests/test_images_list_converter.py` inside `TestImagesListConverter`:

```python
    def test_description_and_index_for_images(self) -> None:
        sbom = {
            "bomFormat": "CycloneDX",
            "specVersion": "1.6",
            "version": 1,
            "components": [
                {
                    "type": "container",
                    "name": "manager",
                    "version": "3.0.0",
                    "description": "Веб-интерфейс управления",
                    "properties": [{"name": "GOST:attack_surface", "value": "no"}],
                },
                {
                    "type": "container",
                    "name": "worker",
                    "version": "3.0.0",
                    "properties": [{"name": "GOST:attack_surface", "value": "no"}],
                },
            ],
        }
        result = ImagesListConverter.convert(sbom)
        assert [img.index for img in result.images] == [0, 1]
        assert result.images[0].description == "Веб-интерфейс управления"
        assert result.images[0].missing_description is False
        assert result.images[1].description is None
        assert result.images[1].missing_description is True

    @pytest.mark.parametrize("description", [None, "", "   ", 123])
    def test_missing_description_for_blank_or_non_string(self, description: object) -> None:
        component = {
            "type": "container",
            "name": "web",
            "version": "1.0",
            "properties": [{"name": "GOST:attack_surface", "value": "no"}],
        }
        if description is not None:
            component["description"] = description
        sbom = {
            "bomFormat": "CycloneDX",
            "specVersion": "1.6",
            "version": 1,
            "components": [component],
        }
        result = ImagesListConverter.convert(sbom)
        assert result.images[0].description is None
        assert result.images[0].missing_description is True

    def test_description_is_trimmed(self) -> None:
        sbom = {
            "bomFormat": "CycloneDX",
            "specVersion": "1.6",
            "version": 1,
            "components": [
                {
                    "type": "container",
                    "name": "web",
                    "version": "1.0",
                    "description": "  Веб-интерфейс  ",
                    "properties": [{"name": "GOST:attack_surface", "value": "no"}],
                }
            ],
        }
        result = ImagesListConverter.convert(sbom)
        assert result.images[0].description == "Веб-интерфейс"

    def test_index_matches_final_components_after_promotion(self) -> None:
        sbom = {
            "bomFormat": "CycloneDX",
            "specVersion": "1.6",
            "version": 1,
            "components": [
                {
                    "type": "application",
                    "name": "app",
                    "version": "1.0",
                    "components": [
                        {
                            "type": "container",
                            "name": "gateway",
                            "version": "2.0",
                            "description": "Шлюз",
                            "properties": [{"name": "GOST:attack_surface", "value": "yes"}],
                        }
                    ],
                },
                {
                    "type": "container",
                    "name": "db",
                    "version": "14",
                    "description": "База данных",
                    "properties": [{"name": "GOST:attack_surface", "value": "no"}],
                },
            ],
        }
        result = ImagesListConverter.convert(sbom)
        components = result.images_list["components"]
        assert [comp["name"] for comp in components] == ["gateway", "db"]
        assert [img.index for img in result.images] == [0, 1]
        assert result.images[0].description == "Шлюз"
        assert result.images[1].description == "База данных"

    def test_index_with_non_deduped_images_without_purl(self) -> None:
        sbom = {
            "bomFormat": "CycloneDX",
            "specVersion": "1.6",
            "version": 1,
            "components": [
                {
                    "type": "container",
                    "name": "web",
                    "version": "1.0",
                    "description": "Первый",
                    "properties": [{"name": "GOST:attack_surface", "value": "no"}],
                },
                {
                    "type": "container",
                    "name": "web",
                    "version": "1.0",
                    "description": "Второй",
                    "properties": [{"name": "GOST:attack_surface", "value": "no"}],
                },
            ],
        }
        result = ImagesListConverter.convert(sbom)
        assert [img.index for img in result.images] == [0, 1]
        assert [img.description for img in result.images] == ["Первый", "Второй"]
```

- [ ] **Step 2: Run the new tests to verify they fail**

Run: `.venv/bin/python -m pytest tests/test_images_list_converter.py -v -k "description or index"`

Expected: FAIL because `ImageInfo` has no `index`/`description`/`missing_description`.

- [ ] **Step 3: Implement the fields in `images_list_converter.py`**

Change `ImageInfo` at `src/purl_resolver/sbom/images_list_converter.py:7` to:

```python
@dataclass
class ImageInfo:
    index: int
    name: str | None
    version: str | None
    missing_components: bool = False
    missing_name: bool = False
    missing_version: bool = False
    missing_properties: bool = False
    description: str | None = None
    missing_description: bool = False
    duplicates_removed: int = 0
```

In `_build_image_infos` (`src/purl_resolver/sbom/images_list_converter.py:98`), iterate with `enumerate(components)` and compute:

```python
raw_description = comp.get("description")
description = (
    raw_description.strip()
    if isinstance(raw_description, str) and raw_description.strip()
    else None
)
```

Pass `index=index`, `description=description`, `missing_description=description is None` to `ImageInfo(...)`. Keep the existing name/version/purl logic unchanged.

- [ ] **Step 4: Run the converter tests**

Run: `.venv/bin/python -m pytest tests/test_images_list_converter.py -v`

Expected: PASS.

- [ ] **Step 5: Add the API response fields**

In `src/purl_resolver/routes/images_list.py`, inside the `images` list comprehension, add:

```python
"index": img.index,
"description": img.description,
"missing_description": img.missing_description,
```

- [ ] **Step 6: Extend the API response-shape test**

In `TestImagesListConverterAPI.test_convert_response_shape` (`tests/test_images_list_converter.py`), inside the existing `if data["images"]:` block, add:

```python
            assert isinstance(img["index"], int)
            assert "description" in img
            assert "missing_description" in img
            assert isinstance(img["missing_description"], bool)
```

Also add a dedicated test in `TestImagesListConverterAPI`:

```python
    def test_convert_response_includes_description(self, client: TestClient) -> None:
        sbom = {
            "bomFormat": "CycloneDX",
            "specVersion": "1.6",
            "version": 1,
            "components": [
                {"type": "container", "name": "web", "version": "1.0",
                 "description": "Веб-интерфейс",
                 "properties": [{"name": "GOST:attack_surface", "value": "no"}]}
            ],
        }
        response = client.post(
            "/api/v1/convert/images-list",
            files={"file": ("test.json", json.dumps(sbom), "application/json")},
        )
        assert response.status_code == 200
        img = response.json()["images"][0]
        assert img["index"] == 0
        assert img["description"] == "Веб-интерфейс"
        assert img["missing_description"] is False
```

- [ ] **Step 7: Run the full backend suite**

Run: `.venv/bin/python -m pytest -q`

Expected: all tests pass (if only network e2e tests fail, rerun `SKIP_E2E=1 .venv/bin/python -m pytest -q`).

- [ ] **Step 8: Commit**

```bash
git add src/purl_resolver/sbom/images_list_converter.py src/purl_resolver/routes/images_list.py tests/test_images_list_converter.py
git commit -m "feat(images-list): expose description and component index"
```

---

### Task 2: Editable description column and status

**Files:**
- Modify: `frontend/src/types/api.ts`
- Modify: `frontend/src/i18n/locales/ru.json`
- Modify: `frontend/src/i18n/locales/en.json`
- Modify: `frontend/src/views/ImagesListConverter.vue`
- Test: `frontend/src/views/ImagesListConverter.test.ts`

**Interfaces:**
- Consumes: API fields from Task 1.
- Produces: `ImageItem.index: number`, `ImageItem.description: string | null`, `ImageItem.missing_description: boolean`; in the view, `descriptions: Ref<Record<number, string>>` and `isDescriptionFilled(img: ImageItem): boolean`; DOM hooks `.description-input` and `.description-status`.

- [ ] **Step 1: Update the shared API type**

In `frontend/src/types/api.ts`, replace `ImageItem` with:

```ts
export interface ImageItem {
  index: number
  name: string | null
  version: string | null
  description: string | null
  missing_components: boolean
  missing_name: boolean
  missing_version: boolean
  missing_properties: boolean
  missing_description: boolean
  duplicates_removed: number
}
```

- [ ] **Step 2: Add i18n keys**

In both locales, add to `imagesListConverter`:

`ru.json`:

```json
    "description": "Описание",
    "descriptionPopulated": "Заполнено поле Description",
    "descriptionFor": "Описание образа {name}",
```

`en.json`:

```json
    "description": "Description",
    "descriptionPopulated": "Description field populated",
    "descriptionFor": "Description for image {name}",
```

- [ ] **Step 3: Update the test fixture and write failing UI tests**

In `frontend/src/views/ImagesListConverter.test.ts`, replace `okResponse` with a fixture whose images match the new `ImageItem` shape and whose `images_list` has real components:

```ts
const okResponse: ImagesListResponse = {
  was_transformed: false,
  images: [
    {
      index: 0,
      name: 'nginx',
      version: '1.25.0',
      description: 'Web server',
      missing_components: false,
      missing_name: false,
      missing_version: false,
      missing_properties: false,
      missing_description: false,
      duplicates_removed: 0,
    },
    {
      index: 1,
      name: 'redis',
      version: null,
      description: null,
      missing_components: true,
      missing_name: false,
      missing_version: true,
      missing_properties: false,
      missing_description: true,
      duplicates_removed: 0,
    },
  ],
  images_list: {
    bomFormat: 'CycloneDX',
    components: [
      { type: 'container', name: 'nginx', version: '1.25.0', description: 'Web server' },
      { type: 'container', name: 'redis' },
    ],
  },
}
```

Change the existing `beforeEach` so every conversion returns a fresh copy (downloads mutate `images_list`):

```ts
  beforeEach(() => {
    setActivePinia(createPinia())
    vi.clearAllMocks()
    convertMock.mockImplementation(() => Promise.resolve(structuredClone(okResponse)))
  })
```

Add tests:

```ts
  it('renders editable descriptions prefilled from the response', async () => {
    const wrapper = await convertOk()
    const inputs = wrapper.findAll('textarea.description-input')
    expect(inputs).toHaveLength(2)
    expect((inputs[0].element as HTMLTextAreaElement).value).toBe('Web server')
    expect((inputs[1].element as HTMLTextAreaElement).value).toBe('')
    const rows = wrapper.findAll('tbody tr')
    expect(rows[0].find('.description-status').text()).toBe('\u2713')
    expect(rows[1].find('.description-status').text()).toBe('\u2717')
  })

  it('toggles the description status as the user types', async () => {
    const wrapper = await convertOk()
    const rows = wrapper.findAll('tbody tr')
    const input = wrapper.findAll('textarea.description-input')[1]
    await input.setValue('Cache')
    expect(rows[1].find('.description-status').text()).toBe('\u2713')
    await input.setValue('   ')
    expect(rows[1].find('.description-status').text()).toBe('\u2717')
  })
```

Add a test helper near `mountConverter`:

```ts
async function convertOk() {
  const wrapper = mountConverter()
  await flushPromises()
  const file = new File(['{}'], 'sbom.json', { type: 'application/json' })
  await wrapper.findComponent({ name: 'FileUploadZone' }).vm.$emit('file-selected', file)
  await flushPromises()
  await wrapper.find('.toolbar button').trigger('click')
  await flushPromises()
  return wrapper
}
```

- [ ] **Step 4: Run the new tests to verify they fail**

Run: `npm --prefix frontend run test -- ImagesListConverter`

Expected: FAIL because there is no `textarea.description-input` and no `.description-status`.

- [ ] **Step 5: Implement the editing state and columns**

In `frontend/src/views/ImagesListConverter.vue`:

- Import `computed` and the `ImageItem` type.
- Add state:

```ts
const descriptions = ref<Record<number, string>>({})

function isDescriptionFilled(img: ImageItem): boolean {
  return (descriptions.value[img.index] ?? '').trim() !== ''
}
```

- Reset `descriptions.value = {}` in `onFileSelected` and before the request in `handleConvert`.
- After a successful response, set:

```ts
descriptions.value = Object.fromEntries(
  res.images.map((img) => [img.index, img.description ?? '']),
)
```

- Add two `<th>` elements after the Properties header:

```html
<th>{{ t('imagesListConverter.description') }}</th>
<th>{{ t('imagesListConverter.descriptionPopulated') }}</th>
```

- Add two `<td>` elements after the Properties cell:

```html
<td>
  <textarea
    v-model="descriptions[img.index]"
    class="description-input"
    rows="2"
    :aria-label="t('imagesListConverter.descriptionFor', { name: img.name || '—' })"
  ></textarea>
</td>
<td class="description-status">
  <span :class="isDescriptionFilled(img) ? 'flag-ok' : 'flag-present'">
    {{ isDescriptionFilled(img) ? '\u2713' : '\u2717' }}
  </span>
</td>
```

- Add scoped styles:

```css
.description-input {
  width: 100%;
  min-width: 220px;
  resize: vertical;
  font: inherit;
  padding: 0.4rem 0.5rem;
  border: 1px solid var(--color-card-border);
  border-radius: var(--border-radius);
  background: var(--color-card-bg);
  color: inherit;
}
```

- [ ] **Step 6: Run the frontend tests**

Run: `npm --prefix frontend run test -- ImagesListConverter`

Expected: PASS for all tests in the file.

- [ ] **Step 7: Commit**

```bash
git add frontend/src/types/api.ts frontend/src/i18n/locales/ru.json frontend/src/i18n/locales/en.json frontend/src/views/ImagesListConverter.vue frontend/src/views/ImagesListConverter.test.ts
git commit -m "feat(images-list): edit image descriptions in results table"
```

---

### Task 3: Warning for any incomplete image field

**Files:**
- Modify: `frontend/src/i18n/locales/ru.json`
- Modify: `frontend/src/i18n/locales/en.json`
- Modify: `frontend/src/views/ImagesListConverter.vue`
- Test: `frontend/src/views/ImagesListConverter.test.ts`

**Interfaces:**
- Consumes: `descriptions`, `isDescriptionFilled`, and API completeness flags from Task 2.
- Produces: computed `deficiencyFields: string[]` and `affectedCount: number`; DOM hook `.completeness-warning`.

- [ ] **Step 1: Add i18n keys for the warning**

In both locales, add to `imagesListConverter`:

`ru.json`:

```json
    "deficiencies": "Незаполненные поля: {fields}. Образов с замечаниями: {count} из {total}.",
    "fieldComponents": "компоненты",
    "fieldName": "имя",
    "fieldVersion": "версия",
    "fieldProperties": "Properties",
    "fieldDescription": "описание",
```

`en.json`:

```json
    "deficiencies": "Unfilled fields: {fields}. Images with issues: {count} of {total}.",
    "fieldComponents": "components",
    "fieldName": "name",
    "fieldVersion": "version",
    "fieldProperties": "Properties",
    "fieldDescription": "description",
```

- [ ] **Step 2: Write failing warning tests**

In `frontend/src/views/ImagesListConverter.test.ts`, add a builder for a fully complete response:

```ts
function completeResponse(): ImagesListResponse {
  return {
    was_transformed: false,
    images: [
      {
        index: 0,
        name: 'nginx',
        version: '1.25.0',
        description: 'Web server',
        missing_components: false,
        missing_name: false,
        missing_version: false,
        missing_properties: false,
        missing_description: false,
        duplicates_removed: 0,
      },
    ],
    images_list: {
      bomFormat: 'CycloneDX',
      components: [
        { type: 'container', name: 'nginx', version: '1.25.0', description: 'Web server' },
      ],
    },
  }
}
```

Add tests:

```ts
  it('does not warn when every field is filled', async () => {
    convertMock.mockResolvedValueOnce(completeResponse())
    const wrapper = await convertOk()
    expect(wrapper.find('.completeness-warning').exists()).toBe(false)
  })

  it('warns about a missing version even when description is filled', async () => {
    const response = completeResponse()
    response.images[0].missing_version = true
    convertMock.mockResolvedValueOnce(response)
    const wrapper = await convertOk()
    const warning = wrapper.find('.completeness-warning')
    expect(warning.exists()).toBe(true)
    expect(warning.text()).toContain('version')
    expect(warning.text()).toContain('1 of 1')
  })

  it('removes the warning live when the missing description is filled', async () => {
    const response = completeResponse()
    response.images[0].description = null
    response.images[0].missing_description = true
    convertMock.mockResolvedValueOnce(response)
    const wrapper = await convertOk()
    expect(wrapper.find('.completeness-warning').text()).toContain('description')
    await wrapper.find('textarea.description-input').setValue('Web server')
    expect(wrapper.find('.completeness-warning').exists()).toBe(false)
  })

  it('does not warn for duplicates removed alone', async () => {
    const response = completeResponse()
    response.images[0].duplicates_removed = 3
    convertMock.mockResolvedValueOnce(response)
    const wrapper = await convertOk()
    expect(wrapper.find('.completeness-warning').exists()).toBe(false)
  })
```

- [ ] **Step 3: Run the new tests to verify they fail**

Run: `npm --prefix frontend run test -- ImagesListConverter`

Expected: FAIL because `.completeness-warning` does not exist.

- [ ] **Step 4: Implement the computed warning**

In `frontend/src/views/ImagesListConverter.vue`, add:

```ts
const deficiencyFields = computed<string[]>(() => {
  if (!result.value) return []
  const images = result.value.images
  const fields: string[] = []
  if (images.some((img) => img.missing_components)) fields.push(t('imagesListConverter.fieldComponents'))
  if (images.some((img) => img.missing_name)) fields.push(t('imagesListConverter.fieldName'))
  if (images.some((img) => img.missing_version)) fields.push(t('imagesListConverter.fieldVersion'))
  if (images.some((img) => img.missing_properties)) fields.push(t('imagesListConverter.fieldProperties'))
  if (images.some((img) => !isDescriptionFilled(img))) fields.push(t('imagesListConverter.fieldDescription'))
  return fields
})

const affectedCount = computed<number>(() => {
  if (!result.value) return 0
  return result.value.images.filter(
    (img) =>
      img.missing_components ||
      img.missing_name ||
      img.missing_version ||
      img.missing_properties ||
      !isDescriptionFilled(img),
  ).length
})
```

Add the banner immediately after the `.status-card` block and before the download `.toolbar`:

```html
<div v-if="deficiencyFields.length > 0" class="completeness-warning" role="status">
  {{ t('imagesListConverter.deficiencies', {
    fields: deficiencyFields.join(', '),
    count: affectedCount,
    total: result.images.length,
  }) }}
</div>
```

Add scoped styles:

```css
.completeness-warning {
  background: var(--color-warning-bg);
  border: 1px solid var(--color-warning-border);
  border-radius: var(--border-radius);
  color: var(--color-warning);
  padding: 0.75rem 1rem;
  margin-top: 1rem;
}
```

- [ ] **Step 5: Run the frontend tests**

Run: `npm --prefix frontend run test -- ImagesListConverter`

Expected: PASS.

- [ ] **Step 6: Commit**

```bash
git add frontend/src/i18n/locales/ru.json frontend/src/i18n/locales/en.json frontend/src/views/ImagesListConverter.vue frontend/src/views/ImagesListConverter.test.ts
git commit -m "feat(images-list): warn about any incomplete image fields"
```

---

### Task 4: Write edited descriptions into the downloaded list

**Files:**
- Modify: `frontend/src/views/ImagesListConverter.vue`
- Test: `frontend/src/views/ImagesListConverter.test.ts`

**Interfaces:**
- Consumes: `descriptions`, `result`, `imagesListData` from Tasks 2 and 3.
- Produces: `downloadResult()` merges trimmed descriptions into `imagesListData.components[index]` and deletes empty descriptions before calling `downloadJson`.

- [ ] **Step 1: Mock `downloadJson` and replace the download test**

In `frontend/src/views/ImagesListConverter.test.ts`, add at the top:

```ts
import { downloadJson } from '../composables/useDownload'
```

and next to the existing `vi.mock('../api/images', ...)`:

```ts
vi.mock('../composables/useDownload', () => ({
  downloadJson: vi.fn(),
}))
```

Replace the existing test `triggers JSON download when "Download image list" is clicked` with:

```ts
  it('downloads the converted images list', async () => {
    const wrapper = await convertOk()
    const downloadBtn = wrapper.findAll('.toolbar button').find((b) => b.text().includes('Download'))
    await downloadBtn!.trigger('click')
    expect(downloadJson).toHaveBeenCalledWith(okResponse.images_list, 'sbom_images_list.json', 4)
  })
```

- [ ] **Step 2: Write failing download-merge tests**

Add to the same file:

```ts
  it('writes trimmed descriptions at their component index', async () => {
    const wrapper = await convertOk()
    const inputs = wrapper.findAll('textarea.description-input')
    await inputs[0].setValue('  Updated web server  ')
    await inputs[1].setValue('Cache')
    const downloadBtn = wrapper.findAll('.toolbar button').find((b) => b.text().includes('Download'))
    await downloadBtn!.trigger('click')

    const payload = vi.mocked(downloadJson).mock.calls.at(-1)![0] as {
      components: Array<Record<string, unknown>>
    }
    expect(payload.components[0].description).toBe('Updated web server')
    expect(payload.components[0].name).toBe('nginx')
    expect(payload.components[1].description).toBe('Cache')
  })

  it('deletes the description key when the field is cleared', async () => {
    const wrapper = await convertOk()
    await wrapper.findAll('textarea.description-input')[0].setValue('   ')
    const downloadBtn = wrapper.findAll('.toolbar button').find((b) => b.text().includes('Download'))
    await downloadBtn!.trigger('click')

    const payload = vi.mocked(downloadJson).mock.calls.at(-1)![0] as {
      components: Array<Record<string, unknown>>
    }
    expect('description' in payload.components[0]).toBe(false)
    expect(payload.components[0].name).toBe('nginx')
  })

  it('downloads even while the completeness warning is visible', async () => {
    const wrapper = await convertOk()
    expect(wrapper.find('.completeness-warning').exists()).toBe(true)
    const downloadBtn = wrapper.findAll('.toolbar button').find((b) => b.text().includes('Download'))
    await downloadBtn!.trigger('click')
    expect(downloadJson).toHaveBeenCalledTimes(1)
  })

  it('skips images whose index has no matching component', async () => {
    const response = completeResponse()
    response.images.push({
      index: 99,
      name: 'ghost',
      version: '1.0',
      description: null,
      missing_components: false,
      missing_name: false,
      missing_version: false,
      missing_properties: false,
      missing_description: true,
      duplicates_removed: 0,
    })
    convertMock.mockResolvedValueOnce(response)
    const wrapper = await convertOk()
    await wrapper.findAll('textarea.description-input')[1].setValue('Ghost image')
    const downloadBtn = wrapper.findAll('.toolbar button').find((b) => b.text().includes('Download'))
    await downloadBtn!.trigger('click')
    expect(downloadJson).toHaveBeenCalledTimes(1)
    const payload = vi.mocked(downloadJson).mock.calls.at(-1)![0] as {
      components: Array<Record<string, unknown>>
    }
    expect(payload.components).toHaveLength(1)
    expect(payload.components[0].name).toBe('nginx')
  })

  it('produces the same payload on repeated downloads', async () => {
    const wrapper = await convertOk()
    await wrapper.findAll('textarea.description-input')[1].setValue('Cache')
    const downloadBtn = wrapper.findAll('.toolbar button').find((b) => b.text().includes('Download'))
    await downloadBtn!.trigger('click')
    await downloadBtn!.trigger('click')
    const calls = vi.mocked(downloadJson).mock.calls
    expect(calls).toHaveLength(2)
    const first = calls[0][0] as { components: Array<Record<string, unknown>> }
    const second = calls[1][0] as { components: Array<Record<string, unknown>> }
    expect(second.components[1].description).toBe('Cache')
    expect(first.components[1].description).toBe(second.components[1].description)
  })
```

- [ ] **Step 3: Run the new tests to verify they fail**

Run: `npm --prefix frontend run test -- ImagesListConverter`

Expected: the new merge tests FAIL because `downloadResult` does not write descriptions; the replaced download test may already pass or fail depending on the mock.

- [ ] **Step 4: Implement the merge in `downloadResult`**

Replace `downloadResult` in `frontend/src/views/ImagesListConverter.vue` with:

```ts
function downloadResult() {
  if (!imagesListData.value || !selectedFile.value || !result.value) return

  const list = imagesListData.value as { components?: unknown }
  const components = Array.isArray(list.components) ? list.components : []
  for (const img of result.value.images) {
    const component = components[img.index]
    if (!component || typeof component !== 'object') continue
    const value = (descriptions.value[img.index] ?? '').trim()
    const target = component as Record<string, unknown>
    if (value) target.description = value
    else delete target.description
  }

  const store = useSettingsStore()
  downloadJson(imagesListData.value, selectedFile.value.name.replace(/\.json$/, '') + '_images_list.json', store.jsonIndent)
}
```

- [ ] **Step 5: Run the frontend tests**

Run: `npm --prefix frontend run test -- ImagesListConverter`

Expected: PASS.

- [ ] **Step 6: Run the full frontend test and build**

Run: `npm --prefix frontend run test && npm --prefix frontend run build`

Expected: all tests pass and type-check/build succeeds.

- [ ] **Step 7: Commit**

```bash
git add frontend/src/views/ImagesListConverter.vue frontend/src/views/ImagesListConverter.test.ts
git commit -m "feat(images-list): write edited descriptions into downloaded list"
```

---

### Task 5: Update project specs

**Files:**
- Modify: `specs/contracts/api-contract.md`
- Modify: `specs/domains/web-ui.md`
- Modify: `specs/INDEX.md`

**Interfaces:**
- Consumes: final behavior from Tasks 1–4.
- Produces: current-state documentation only; no code changes.

- [ ] **Step 1: Update the API contract**

In `specs/contracts/api-contract.md`, in the `POST /api/v1/convert/images-list` success example, add to each `images` element:

```json
      "index": 0,
      "description": "Веб-интерфейс управления продуктом",
      "missing_description": false
```

In the bullet list under the example, add:

```markdown
- `index` — zero-based position of the component in `images_list.components`; stable for the response and used by the UI to merge edited descriptions
- `description` — the component's trimmed `description`, or `null` when it is absent, empty, whitespace-only, or not a string
- `missing_description` — `true` when `description` is `null`
```

State that the change is additive and existing consumers are unaffected.

- [ ] **Step 2: Update the web UI spec**

In `specs/domains/web-ui.md` in the "Images List Conversion" section, after the flow diagram, add a paragraph covering:

- the results table has an editable `Description` field per image and a `Description field populated` status column;
- existing descriptions are prefilled; whitespace-only values count as missing;
- a warning is shown above the download button when any displayed completeness flag is set, including an empty description; the warning updates live and never disables download;
- `duplicates_removed` alone does not trigger the warning;
- on download, trimmed descriptions are written to the matching top-level component, empty descriptions are removed rather than written as `""`, and no other component fields change.

- [ ] **Step 3: Update the specs index**

In `specs/INDEX.md` Task → Spec Mapping table add:

```markdown
| Add or edit image descriptions in the images list | `contracts/api-contract.md`, `domains/web-ui.md` |
```

- [ ] **Step 4: Verify the spec edits**

Run: `grep -n "missing_description\|descriptionPopulated\|Description field populated\|index" specs/contracts/api-contract.md specs/domains/web-ui.md`

Expected: the new fields and behavior are present in both files.

- [ ] **Step 5: Commit**

```bash
git add specs/contracts/api-contract.md specs/domains/web-ui.md specs/INDEX.md
git commit -m "docs: document image description editing and warnings"
```
