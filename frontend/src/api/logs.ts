import { apiFetch } from './client'
import type {
  LogEntry,
  LogHistoryResponse,
  LogLevel,
  LogResetEvent,
  LogStreamHello,
} from '../types/api'

export type LogStreamStatus = 'connecting' | 'live' | 'reconnecting' | 'closed'

export interface LogHistoryParams {
  limit?: number
  level?: LogLevel
  logger?: string
  job_id?: string
  q?: string
}

export function fetchLogHistory(
  params: LogHistoryParams = {},
): Promise<LogHistoryResponse> {
  const search = new URLSearchParams()
  for (const [key, value] of Object.entries(params)) {
    if (value !== undefined && value !== null && value !== '') {
      search.set(key, String(value))
    }
  }
  const query = search.toString()
  return apiFetch<LogHistoryResponse>(
    `/api/v1/logs/history${query ? `?${query}` : ''}`,
  )
}

export interface LogStreamHandlers {
  onHello?: (hello: LogStreamHello) => void
  onEntry?: (entry: LogEntry) => void
  onReset?: (event: LogResetEvent) => void
  onDropped?: (event: { count: number }) => void
  onStatus?: (status: LogStreamStatus) => void
}

export interface LogStreamOptions {
  initial?: number
  after?: string | null
  handlers: LogStreamHandlers
}

export interface LogStreamHandle {
  source: EventSource
  close: () => void
}

function parseJson<T>(event: MessageEvent): T | null {
  try {
    return JSON.parse(event.data) as T
  } catch {
    return null
  }
}

export function openLogStream(options: LogStreamOptions): LogStreamHandle {
  const search = new URLSearchParams({ initial: String(options.initial ?? 200) })
  if (options.after) search.set('after', options.after)
  const source = new EventSource(`/api/v1/logs/stream?${search.toString()}`)
  options.handlers.onStatus?.('connecting')

  source.addEventListener('hello', (event) => {
    const data = parseJson<LogStreamHello>(event as MessageEvent)
    if (data) options.handlers.onHello?.(data)
  })
  source.addEventListener('log', (event) => {
    const data = parseJson<LogEntry>(event as MessageEvent)
    if (data) options.handlers.onEntry?.(data)
  })
  source.addEventListener('reset', (event) => {
    const data = parseJson<LogResetEvent>(event as MessageEvent)
    if (data) options.handlers.onReset?.(data)
  })
  source.addEventListener('dropped', (event) => {
    const data = parseJson<{ count: number }>(event as MessageEvent)
    if (data) options.handlers.onDropped?.(data)
  })
  source.onopen = () => options.handlers.onStatus?.('live')
  source.onerror = () => {
    options.handlers.onStatus?.(
      source.readyState === EventSource.CLOSED ? 'closed' : 'reconnecting',
    )
  }

  return {
    source,
    close: () => {
      source.close()
      options.handlers.onStatus?.('closed')
    },
  }
}
