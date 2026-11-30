import { beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises } from '@vue/test-utils'
import { mountWithI18n } from '../tests/i18n'

const streamHandlers: { current: any } = { current: null }
const closeMock = vi.fn()
const openLogStreamMock = vi.fn((options: any) => {
  streamHandlers.current = options.handlers
  return { source: {}, close: closeMock }
})
const getSettingsMock = vi.fn()

vi.mock('../api/logs', () => ({
  openLogStream: (options: unknown) => openLogStreamMock(options),
  fetchLogHistory: vi.fn(),
}))
vi.mock('../api/settings', () => ({
  getSettings: () => getSettingsMock(),
}))

import Logs from './Logs.vue'

function logEntry(overrides: Record<string, unknown> = {}) {
  return {
    seq: 1,
    timestamp: '2026-11-30T09:57:32.123Z',
    level: 'INFO',
    logger: 'service',
    job_id: null,
    message: 'hello',
    exc_text: null,
    pid: 1,
    ...overrides,
  }
}

function emitEntry(overrides: Record<string, unknown> = {}) {
  streamHandlers.current.onEntry(logEntry(overrides))
}

async function mountLogs() {
  const wrapper = mountWithI18n(Logs, {
    global: { stubs: { RouterLink: true } },
  })
  await flushPromises()
  return wrapper
}

describe('Logs.vue', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    streamHandlers.current = null
    getSettingsMock.mockResolvedValue({ log_level: 'INFO' })
    Object.defineProperty(navigator, 'clipboard', {
      configurable: true,
      value: { writeText: vi.fn().mockResolvedValue(undefined) },
    })
    localStorage.clear()
  })

  it('opens the stream with initial backlog and renders entries', async () => {
    const wrapper = await mountLogs()
    expect(openLogStreamMock).toHaveBeenCalledWith(
      expect.objectContaining({ initial: 200 }),
    )
    streamHandlers.current.onHello({ session_id: 's1', pid: 1 })
    emitEntry({ message: 'first' })
    await flushPromises()
    expect(wrapper.findAll('[data-test="logs-entry"]')).toHaveLength(1)
    expect(wrapper.text()).toContain('first')
  })

  it('filters by minimum level, logger, job id and search', async () => {
    const wrapper = await mountLogs()
    streamHandlers.current.onHello({ session_id: 's1', pid: 1 })
    emitEntry({ seq: 1, level: 'INFO', logger: 'service', message: 'alpha' })
    emitEntry({ seq: 2, level: 'ERROR', logger: 'resolver.llm', message: 'beta', job_id: 'job-a' })
    emitEntry({ seq: 3, level: 'DEBUG', logger: 'service', message: 'gamma' })
    await flushPromises()
    expect(wrapper.findAll('[data-test="logs-entry"]')).toHaveLength(2)

    await wrapper.find('[data-test="logs-filter-level"]').setValue('ERROR')
    expect(wrapper.findAll('[data-test="logs-entry"]')).toHaveLength(1)
    expect(wrapper.text()).toContain('beta')

    await wrapper.find('[data-test="logs-filter-level"]').setValue('DEBUG')
    await wrapper.find('[data-test="logs-filter-logger"]').setValue('resolver.llm')
    expect(wrapper.findAll('[data-test="logs-entry"]')).toHaveLength(1)

    await wrapper.find('[data-test="logs-filter-logger"]').setValue('')
    await wrapper.find('[data-test="logs-filter-job"]').setValue('job-')
    expect(wrapper.findAll('[data-test="logs-entry"]')).toHaveLength(1)

    await wrapper.find('[data-test="logs-filter-job"]').setValue('')
    await wrapper.find('[data-test="logs-filter-search"]').setValue('ALPHA')
    expect(wrapper.findAll('[data-test="logs-entry"]')).toHaveLength(1)
    expect(wrapper.text()).toContain('alpha')
  })

  it('pauses the view without dropping incoming entries', async () => {
    const wrapper = await mountLogs()
    streamHandlers.current.onHello({ session_id: 's1', pid: 1 })
    emitEntry({ seq: 1, message: 'one' })
    await flushPromises()
    await wrapper.find('[data-test="logs-pause"]').trigger('click')
    emitEntry({ seq: 2, message: 'two' })
    await flushPromises()
    expect(wrapper.findAll('[data-test="logs-entry"]')).toHaveLength(1)
    expect(wrapper.text()).toContain('1')
    await wrapper.find('[data-test="logs-resume"]').trigger('click')
    expect(wrapper.findAll('[data-test="logs-entry"]')).toHaveLength(2)
    expect(wrapper.text()).toContain('two')
  })

  it('clears the view and copies visible lines', async () => {
    const wrapper = await mountLogs()
    streamHandlers.current.onHello({ session_id: 's1', pid: 1 })
    emitEntry({ message: 'copy me' })
    await flushPromises()
    await wrapper.find('[data-test="logs-copy"]').trigger('click')
    expect(navigator.clipboard.writeText).toHaveBeenCalledWith(
      expect.stringContaining('copy me'),
    )
    await wrapper.find('[data-test="logs-clear"]').trigger('click')
    expect(wrapper.findAll('[data-test="logs-entry"]')).toHaveLength(0)
  })

  it('shows reset, dropped, connection and trace states', async () => {
    const wrapper = await mountLogs()
    streamHandlers.current.onHello({ session_id: 's1', pid: 1 })
    streamHandlers.current.onReset({ reason: 'new_session', session_id: 's1' })
    streamHandlers.current.onDropped({ count: 3 })
    streamHandlers.current.onStatus('reconnecting')
    emitEntry({ message: 'failed', exc_text: 'Traceback boom' })
    await flushPromises()
    expect(wrapper.find('[data-test="logs-reset-banner"]').exists()).toBe(true)
    expect(wrapper.find('[data-test="logs-dropped-banner"]').text()).toContain('3')
    expect(wrapper.find('[data-test="logs-status"]').text()).toContain('Reconnecting')
    await wrapper.find('[data-test="logs-trace-toggle"]').trigger('click')
    expect(wrapper.find('[data-test="logs-trace"]').text()).toContain('Traceback boom')
  })

  it('shows the capture level hint from settings', async () => {
    getSettingsMock.mockResolvedValue({ log_level: 'WARNING' })
    const wrapper = await mountLogs()
    expect(wrapper.find('[data-test="logs-hint-level"]').text()).toContain('WARNING')
  })

  it('persists the selected timezone', async () => {
    const wrapper = await mountLogs()
    await wrapper.find('[data-test="logs-timezone"]').setValue('local')
    expect(localStorage.getItem('logsTimezone')).toBe('local')
    await wrapper.find('[data-test="logs-timezone"]').setValue('utc')
    expect(localStorage.getItem('logsTimezone')).toBe('utc')
  })

  it('resumes live and clears stale state when the timeline resets', async () => {
    const wrapper = await mountLogs()
    streamHandlers.current.onHello({ session_id: 's1', pid: 1 })
    emitEntry({ seq: 1, message: 'before', exc_text: 'boom one' })
    emitEntry({ seq: 2, message: 'second' })
    await flushPromises()
    await wrapper.find('[data-test="logs-trace-toggle"]').trigger('click')
    expect(wrapper.find('[data-test="logs-trace"]').exists()).toBe(true)

    await wrapper.find('[data-test="logs-pause"]').trigger('click')
    emitEntry({ seq: 3, message: 'while paused' })
    streamHandlers.current.onDropped({ count: 2 })
    await flushPromises()
    expect(wrapper.findAll('[data-test="logs-entry"]')).toHaveLength(2)
    expect(wrapper.find('[data-test="logs-dropped-banner"]').exists()).toBe(true)

    streamHandlers.current.onReset({ reason: 'buffer_overflow', session_id: 's1' })
    emitEntry({ seq: 1, message: 'after reset', exc_text: 'boom two' })
    await flushPromises()

    expect(wrapper.findAll('[data-test="logs-entry"]')).toHaveLength(1)
    expect(wrapper.text()).toContain('after reset')
    expect(wrapper.find('[data-test="logs-pause"]').exists()).toBe(true)
    expect(wrapper.find('[data-test="logs-resume"]').exists()).toBe(false)
    expect(wrapper.find('[data-test="logs-dropped-banner"]').exists()).toBe(false)
    expect(wrapper.find('[data-test="logs-client-dropped-banner"]').exists()).toBe(false)
    expect(wrapper.find('[data-test="logs-trace"]').exists()).toBe(false)
  })

  it('resumes live and clears stale state when a new session starts', async () => {
    const wrapper = await mountLogs()
    streamHandlers.current.onHello({ session_id: 's1', pid: 1 })
    emitEntry({ seq: 1, message: 'old session' })
    await flushPromises()
    await wrapper.find('[data-test="logs-pause"]').trigger('click')
    streamHandlers.current.onDropped({ count: 4 })
    await flushPromises()
    expect(wrapper.find('[data-test="logs-resume"]').exists()).toBe(true)
    expect(wrapper.find('[data-test="logs-dropped-banner"]').exists()).toBe(true)

    streamHandlers.current.onHello({ session_id: 's2', pid: 2 })
    emitEntry({ seq: 1, message: 'new session' })
    await flushPromises()

    expect(wrapper.findAll('[data-test="logs-entry"]')).toHaveLength(1)
    expect(wrapper.text()).toContain('new session')
    expect(wrapper.find('[data-test="logs-pause"]').exists()).toBe(true)
    expect(wrapper.find('[data-test="logs-resume"]').exists()).toBe(false)
    expect(wrapper.find('[data-test="logs-dropped-banner"]').exists()).toBe(false)
  })
})
