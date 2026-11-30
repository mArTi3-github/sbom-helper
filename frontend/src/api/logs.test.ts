import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

const apiFetchMock = vi.fn()
vi.mock('./client', () => ({ apiFetch: (...args: unknown[]) => apiFetchMock(...args) }))

import { fetchLogHistory, openLogStream } from './logs'

class FakeEventSource {
  static CLOSED = 2
  static instances: FakeEventSource[] = []
  url: string
  readyState = 0
  onopen: ((event: Event) => void) | null = null
  onerror: ((event: Event) => void) | null = null
  listeners: Record<string, (event: MessageEvent) => void> = {}
  close = vi.fn()
  constructor(url: string) {
    this.url = url
    FakeEventSource.instances.push(this)
  }
  addEventListener(type: string, listener: (event: MessageEvent) => void) {
    this.listeners[type] = listener
  }
  emit(type: string, data: unknown) {
    this.listeners[type]?.({ data: JSON.stringify(data) } as MessageEvent)
  }
  open() {
    this.readyState = 1
    this.onopen?.(new Event('open'))
  }
}

describe('logs api', () => {
  beforeEach(() => {
    vi.stubGlobal('EventSource', FakeEventSource)
    FakeEventSource.instances = []
    apiFetchMock.mockReset()
  })
  afterEach(() => {
    vi.unstubAllGlobals()
  })

  it('fetches history with filters', async () => {
    apiFetchMock.mockResolvedValue({ entries: [] })
    await fetchLogHistory({ limit: 5, level: 'WARNING', logger: 'service', job_id: 'j1', q: 'x' })
    expect(apiFetchMock.mock.calls[0][0]).toContain('/api/v1/logs/history?')
    const url = apiFetchMock.mock.calls[0][0] as string
    expect(url).toContain('limit=5')
    expect(url).toContain('level=WARNING')
    expect(url).toContain('logger=service')
    expect(url).toContain('job_id=j1')
    expect(url).toContain('q=x')
  })

  it('opens stream and dispatches events', () => {
    const onEntry = vi.fn()
    const onHello = vi.fn()
    const onReset = vi.fn()
    const onDropped = vi.fn()
    const onStatus = vi.fn()
    const handle = openLogStream({
      initial: 10,
      handlers: { onEntry, onHello, onReset, onDropped, onStatus },
    })
    const source = FakeEventSource.instances[0]
    expect(source.url).toBe('/api/v1/logs/stream?initial=10')
    source.emit('hello', { session_id: 's', pid: 1 })
    source.emit('log', { seq: 1 })
    source.emit('reset', { reason: 'new_session' })
    source.emit('dropped', { count: 2 })
    expect(onHello).toHaveBeenCalledWith({ session_id: 's', pid: 1 })
    expect(onEntry).toHaveBeenCalledWith({ seq: 1 })
    expect(onReset).toHaveBeenCalledWith({ reason: 'new_session' })
    expect(onDropped).toHaveBeenCalledWith({ count: 2 })
    source.open()
    expect(onStatus).toHaveBeenCalledWith('live')
    source.readyState = 0
    source.onerror?.(new Event('error'))
    expect(onStatus).toHaveBeenCalledWith('reconnecting')
    handle.close()
    expect(source.close).toHaveBeenCalled()
    expect(onStatus).toHaveBeenCalledWith('closed')
  })
})
