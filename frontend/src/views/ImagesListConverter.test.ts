import { setActivePinia, createPinia } from 'pinia'
import { describe, it, expect, vi, beforeEach } from 'vitest'
import { flushPromises } from '@vue/test-utils'
import { mountWithI18n } from '../tests/i18n'
import ImagesListConverter from './ImagesListConverter.vue'
import { ApiError } from '../api/client'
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

  it('triggers JSON download when "Download image list" is clicked', async () => {
    const createObjectURL = vi.spyOn(URL, 'createObjectURL').mockReturnValue('blob:fake')
    const revokeObjectURL = vi.spyOn(URL, 'revokeObjectURL').mockImplementation(() => {})
    const clickSpy = vi.fn()
    const originalCreate = document.createElement.bind(document)
    const createSpy = vi.spyOn(document, 'createElement').mockImplementation((tag: string) => {
      if (tag === 'a') {
        const anchor = originalCreate('a') as HTMLAnchorElement
        vi.spyOn(anchor, 'click').mockImplementation(clickSpy as () => void)
        return anchor
      }
      return originalCreate(tag)
    })

    const wrapper = mountConverter()
    await flushPromises()
    const file = new File(['{}'], 'sbom.json', { type: 'application/json' })
    await wrapper.findComponent({ name: 'FileUploadZone' }).vm.$emit('file-selected', file)
    await flushPromises()
    await wrapper.find('.toolbar button').trigger('click')
    await flushPromises()

    const buttons = wrapper.findAll('.toolbar button')
    const downloadBtn = buttons.find((b) => b.text().includes('Download'))
    expect(downloadBtn).toBeDefined()
    await downloadBtn!.trigger('click')

    expect(clickSpy).toHaveBeenCalled()
    expect(createObjectURL).toHaveBeenCalled()
    createObjectURL.mockRestore()
    revokeObjectURL.mockRestore()
    createSpy.mockRestore()
  })
})