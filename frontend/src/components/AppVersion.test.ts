import { describe, it, expect, vi, beforeEach } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import { i18n } from '../tests/i18n'
import AppVersion from './AppVersion.vue'
import { getVersion } from '../api/version'

vi.mock('../api/version', () => ({ getVersion: vi.fn() }))

const mocked = vi.mocked(getVersion)

function mountVersion() {
  return mount(AppVersion, { global: { plugins: [i18n] } })
}

describe('AppVersion', () => {
  beforeEach(() => { mocked.mockReset() })

  it('renders version with short sha and date', async () => {
    mocked.mockResolvedValue({
      version: '1.2.3',
      git_sha: 'abcdef1234567890',
      build_date: '2026-12-07T10:00:00Z',
    })
    const wrapper = mountVersion()
    await flushPromises()
    expect(wrapper.text()).toContain('v1.2.3')
    expect(wrapper.text()).toContain('abcdef1')
    expect(wrapper.text()).toContain('2026-12-07')
    expect(wrapper.text()).not.toContain('abcdef1234567890')
  })

  it('omits missing build metadata', async () => {
    mocked.mockResolvedValue({ version: '1.0.0', git_sha: null, build_date: null })
    const wrapper = mountVersion()
    await flushPromises()
    expect(wrapper.text()).toContain('v1.0.0')
    expect(wrapper.find('.app-version-sha').exists()).toBe(false)
    expect(wrapper.find('.app-version-date').exists()).toBe(false)
  })

  it('renders only the sha when the build date is missing', async () => {
    mocked.mockResolvedValue({ version: '1.2.3', git_sha: 'abcdef1234567890', build_date: null })
    const wrapper = mountVersion()
    await flushPromises()
    expect(wrapper.find('.app-version-sha').text()).toContain('abcdef1')
    expect(wrapper.find('.app-version-date').exists()).toBe(false)
    expect(wrapper.text().trim()).toBe('· v1.2.3 · abcdef1')
  })

  it('renders only the date when the sha is missing', async () => {
    mocked.mockResolvedValue({ version: '1.2.3', git_sha: null, build_date: '2026-12-07T10:00:00Z' })
    const wrapper = mountVersion()
    await flushPromises()
    expect(wrapper.find('.app-version-sha').exists()).toBe(false)
    expect(wrapper.find('.app-version-date').text()).toContain('2026-12-07')
    expect(wrapper.text().trim()).toBe('· v1.2.3 · 2026-12-07')
  })

  it('renders nothing when the request fails', async () => {
    mocked.mockRejectedValue(new Error('offline'))
    const wrapper = mountVersion()
    await flushPromises()
    expect(wrapper.find('.app-version').exists()).toBe(false)
    expect(wrapper.text().trim()).toBe('')
  })
})
