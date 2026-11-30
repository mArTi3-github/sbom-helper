import type { LogEntry, LogLevel } from '../types/api'

export const LOG_LEVELS: readonly LogLevel[] = [
  'DEBUG', 'INFO', 'WARNING', 'ERROR', 'CRITICAL',
]

export const LEVEL_RANK: Record<LogLevel, number> = {
  DEBUG: 10,
  INFO: 20,
  WARNING: 30,
  ERROR: 40,
  CRITICAL: 50,
}

export interface LogFilters {
  minLevel: LogLevel
  logger: string | null
  jobId: string
  query: string
}

export function matchesLogFilters(entry: LogEntry, filters: LogFilters): boolean {
  if (LEVEL_RANK[entry.level] < LEVEL_RANK[filters.minLevel]) return false
  if (filters.logger && entry.logger !== filters.logger) return false
  const jobId = filters.jobId.trim().toLowerCase()
  if (jobId && !(entry.job_id ?? '').toLowerCase().includes(jobId)) return false
  const query = filters.query.trim().toLowerCase()
  if (query) {
    const haystack = `${entry.message}\n${entry.exc_text ?? ''}`.toLowerCase()
    if (!haystack.includes(query)) return false
  }
  return true
}

function pad(value: number, size = 2): string {
  return String(value).padStart(size, '0')
}

export function formatLogTime(iso: string, timezone: 'utc' | 'local'): string {
  if (timezone === 'utc') return iso
  const date = new Date(iso)
  if (Number.isNaN(date.getTime())) return iso
  return [
    `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())}`,
    `${pad(date.getHours())}:${pad(date.getMinutes())}:${pad(date.getSeconds())}.${pad(date.getMilliseconds(), 3)}`,
  ].join(' ')
}

export function formatLogLine(entry: LogEntry, timezone: 'utc' | 'local'): string {
  const job = entry.job_id ? ` [job=${entry.job_id}]` : ''
  const line = `${formatLogTime(entry.timestamp, timezone)}  ${entry.level.padEnd(8)}  ${entry.logger}${job}  ${entry.message}`
  return entry.exc_text ? `${line}\n${entry.exc_text}` : line
}
