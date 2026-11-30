import { describe, expect, it } from 'vitest'
import type { LogEntry } from '../types/api'
import {
  formatLogLine,
  formatLogTime,
  matchesLogFilters,
} from './logsFilters'

function entry(overrides: Partial<LogEntry> = {}): LogEntry {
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

describe('logsFilters', () => {
  it('minimum level includes higher severities and excludes lower', () => {
    const filters = { minLevel: 'INFO' as const, logger: null, jobId: '', query: '' }
    expect(matchesLogFilters(entry({ level: 'DEBUG' }), filters)).toBe(false)
    expect(matchesLogFilters(entry({ level: 'INFO' }), filters)).toBe(true)
    expect(matchesLogFilters(entry({ level: 'CRITICAL' }), filters)).toBe(true)
  })

  it('filters by logger exactly and job id by substring', () => {
    const filters = { minLevel: 'DEBUG' as const, logger: 'resolver.llm', jobId: 'AB', query: '' }
    expect(matchesLogFilters(entry({ logger: 'resolver.llm', job_id: 'xabx' }), filters)).toBe(true)
    expect(matchesLogFilters(entry({ logger: 'service', job_id: 'xabx' }), filters)).toBe(false)
  })

  it('searches message and exception text case-insensitively', () => {
    const filters = { minLevel: 'DEBUG' as const, logger: null, jobId: '', query: 'boom' }
    expect(matchesLogFilters(entry({ message: 'BOOM' }), filters)).toBe(true)
    expect(matchesLogFilters(entry({ exc_text: 'Traceback BOOM' }), filters)).toBe(true)
    expect(matchesLogFilters(entry({ message: 'quiet' }), filters)).toBe(false)
  })

  it('keeps UTC timestamps and formats copyable lines', () => {
    const item = entry({ job_id: 'j1', level: 'WARNING', exc_text: 'Traceback' })
    expect(formatLogTime(item.timestamp, 'utc')).toBe(item.timestamp)
    const line = formatLogLine(item, 'utc')
    expect(line).toContain(item.timestamp)
    expect(line).toContain('WARNING')
    expect(line).toContain('service')
    expect(line).toContain('[job=j1]')
    expect(line).toContain('Traceback')
  })

  it('returns the original string for invalid ISO in local mode', () => {
    expect(formatLogTime('not-a-date', 'local')).toBe('not-a-date')
  })

  it('formats valid ISO in local mode with a stable shape', () => {
    expect(formatLogTime('2026-11-30T09:57:32.123Z', 'local')).toMatch(
      /^\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}\.\d{3}$/,
    )
  })
})
