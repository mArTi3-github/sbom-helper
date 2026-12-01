import { setActivePinia, createPinia } from 'pinia'
import { describe, it, expect, vi, beforeEach } from 'vitest'
import { flushPromises } from '@vue/test-utils'
import { mountWithI18n } from '../tests/i18n'
import ImagesListConverter from './ImagesListConverter.vue'
import { ApiError } from '../api/client'
import { downloadJson } from '../composables/useDownload'
import type { ImagesListResponse } from '../types/api'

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

const convertMock = vi.fn()

vi.mock('../api/images', () => ({
  convertImagesList: (file: File) => convertMock(file),
}))

vi.mock('../composables/useDownload', () => ({
  downloadJson: vi.fn(),
}))

function mountConverter() {
  return mountWithI18n(ImagesListConverter)
}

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

describe('ImagesListConverter.vue', () => {
  beforeEach(() => {
    setActivePinia(createPinia())
    vi.clearAllMocks()
    convertMock.mockImplementation(() => Promise.resolve(structuredClone(okResponse)))
  })

  it('renders initial empty state with disabled Convert button', async () => {
    const wrapper = mountConverter()
    await flushPromises()
    expect(wrapper.find('h1').text()).toBe('Generate Images List')
    const button = wrapper.find('.toolbar button')
    expect(button.exists()).toBe(true)
    expect(button.attributes('disabled')).toBeDefined()
    expect(wrapper.find('.results').exists()).toBe(false)
  })

  it('enables Convert button after file is selected and calls API', async () => {
    const wrapper = mountConverter()
    await flushPromises()
    const file = new File(['{}'], 'sbom.json', { type: 'application/json' })
    const uploadZone = wrapper.findComponent({ name: 'FileUploadZone' })
    await uploadZone.vm.$emit('file-selected', file)
    await flushPromises()

    const button = wrapper.find('.toolbar button')
    expect(button.attributes('disabled')).toBeUndefined()
    await button.trigger('click')
    await flushPromises()
    expect(convertMock).toHaveBeenCalledTimes(1)
    expect(convertMock).toHaveBeenCalledWith(file)
  })

  it('renders green status card when was_transformed is false', async () => {
    const wrapper = mountConverter()
    await flushPromises()
    const file = new File(['{}'], 'sbom.json', { type: 'application/json' })
    await wrapper.findComponent({ name: 'FileUploadZone' }).vm.$emit('file-selected', file)
    await flushPromises()
    await wrapper.find('.toolbar button').trigger('click')
    await flushPromises()
    const statusCard = wrapper.find('.status-card')
    expect(statusCard.exists()).toBe(true)
    expect(statusCard.classes()).toContain('status-ok')
    expect(statusCard.text()).toContain('No transformation needed')
  })

  it('renders yellow status card when was_transformed is true', async () => {
    convertMock.mockResolvedValueOnce({ ...okResponse, was_transformed: true })
    const wrapper = mountConverter()
    await flushPromises()
    const file = new File(['{}'], 'sbom.json', { type: 'application/json' })
    await wrapper.findComponent({ name: 'FileUploadZone' }).vm.$emit('file-selected', file)
    await flushPromises()
    await wrapper.find('.toolbar button').trigger('click')
    await flushPromises()
    const statusCard = wrapper.find('.status-card')
    expect(statusCard.classes()).toContain('status-transformed')
    expect(statusCard.text()).toContain('Transformation applied')
  })

  it('renders images table with completeness flags', async () => {
    const wrapper = mountConverter()
    await flushPromises()
    const file = new File(['{}'], 'sbom.json', { type: 'application/json' })
    await wrapper.findComponent({ name: 'FileUploadZone' }).vm.$emit('file-selected', file)
    await flushPromises()
    await wrapper.find('.toolbar button').trigger('click')
    await flushPromises()
    const rows = wrapper.findAll('tbody tr')
    expect(rows.length).toBe(2)
    expect(rows[0].text()).toContain('nginx')
    expect(rows[0].text()).toContain('1.25.0')
    expect(rows[1].text()).toContain('redis')
  })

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

  it('shows API error message on ApiError', async () => {
    convertMock.mockRejectedValueOnce(new ApiError(400, 'invalid_json'))
    const wrapper = mountConverter()
    await flushPromises()
    const file = new File(['{}'], 'sbom.json', { type: 'application/json' })
    await wrapper.findComponent({ name: 'FileUploadZone' }).vm.$emit('file-selected', file)
    await flushPromises()
    await wrapper.find('.toolbar button').trigger('click')
    await flushPromises()
    expect(wrapper.find('.error-msg').exists()).toBe(true)
    expect(wrapper.find('.error-msg').text()).toBe('Invalid JSON format')
    expect(wrapper.find('.results').exists()).toBe(false)
  })

  it('shows network error message on generic Error', async () => {
    convertMock.mockRejectedValueOnce(new Error('network'))
    const wrapper = mountConverter()
    await flushPromises()
    const file = new File(['{}'], 'sbom.json', { type: 'application/json' })
    await wrapper.findComponent({ name: 'FileUploadZone' }).vm.$emit('file-selected', file)
    await flushPromises()
    await wrapper.find('.toolbar button').trigger('click')
    await flushPromises()
    expect(wrapper.find('.error-msg').text()).toContain('Network error')
  })

  it('downloads the converted images list', async () => {
    const wrapper = await convertOk()
    const downloadBtn = wrapper.findAll('.toolbar button').find((b) => b.text().includes('Download'))
    await downloadBtn!.trigger('click')
    expect(downloadJson).toHaveBeenCalledWith(okResponse.images_list, 'sbom_images_list.json', 4)
  })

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
})