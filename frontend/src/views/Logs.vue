<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import { openLogStream } from '../api/logs'
import type { LogStreamHandle, LogStreamStatus } from '../api/logs'
import { getSettings } from '../api/settings'
import type { LogEntry, LogLevel, LogStreamHello } from '../types/api'
import {
  LOG_LEVELS,
  formatLogLine,
  formatLogTime,
  matchesLogFilters,
} from './logsFilters'

const { t } = useI18n()

const MAX_ENTRIES = 5000
const AUTOSCROLL_THRESHOLD = 40

type Timezone = 'utc' | 'local'

const entries = ref<LogEntry[]>([])
const minLevel = ref<LogLevel>('INFO')
const loggerFilter = ref('')
const jobFilter = ref('')
const search = ref('')
const paused = ref(false)
const pausedAtSeq = ref(0)
const autoScroll = ref(true)
const timezone = ref<Timezone>('utc')
const status = ref<LogStreamStatus>('connecting')
const sessionId = ref<string | null>(null)
const lastSeq = ref(0)
const resetBanner = ref(false)
const droppedCount = ref(0)
const clientDropped = ref(0)
const settingsLevel = ref('INFO')
const expandedTraces = ref<Set<number>>(new Set())
const copied = ref(false)
const streamError = ref('')
const logContainer = ref<HTMLElement | null>(null)

let stream: LogStreamHandle | null = null
let copyTimer: number | null = null

const visibleEntries = computed(() => {
  const base = paused.value
    ? entries.value.filter((entry) => entry.seq <= pausedAtSeq.value)
    : entries.value
  return base.filter((entry) =>
    matchesLogFilters(entry, {
      minLevel: minLevel.value,
      logger: loggerFilter.value || null,
      jobId: jobFilter.value,
      query: search.value,
    }),
  )
})

const newCount = computed(() =>
  paused.value
    ? entries.value.filter((entry) => entry.seq > pausedAtSeq.value).length
    : 0,
)

const loggerOptions = computed(() => {
  const loggers = new Set(entries.value.map((entry) => entry.logger))
  if (loggerFilter.value) loggers.add(loggerFilter.value)
  return [...loggers].sort((a, b) => a.localeCompare(b))
})

async function scrollToBottom() {
  await nextTick()
  const container = logContainer.value
  if (container) container.scrollTop = container.scrollHeight
}

function resetTimelineState() {
  entries.value = []
  lastSeq.value = 0
  paused.value = false
  pausedAtSeq.value = 0
  expandedTraces.value = new Set()
  droppedCount.value = 0
  clientDropped.value = 0
}

function onHello(hello: LogStreamHello) {
  if (sessionId.value && hello.session_id !== sessionId.value) {
    resetTimelineState()
    resetBanner.value = false
  }
  sessionId.value = hello.session_id
}

function onEntry(entry: LogEntry) {
  if (entry.seq <= lastSeq.value) return
  lastSeq.value = entry.seq
  entries.value.push(entry)
  const overflow = entries.value.length - MAX_ENTRIES
  if (overflow > 0) {
    entries.value.splice(0, overflow)
    clientDropped.value += overflow
  }
  if (autoScroll.value) void scrollToBottom()
}

function onReset() {
  resetTimelineState()
  resetBanner.value = true
}

function onDropped(event: { count: number }) {
  droppedCount.value += event.count
}

function onStatus(value: LogStreamStatus) {
  status.value = value
}

function openStream() {
  try {
    stream = openLogStream({
      initial: 200,
      handlers: { onHello, onEntry, onReset, onDropped, onStatus },
    })
  } catch (error) {
    streamError.value = error instanceof Error ? error.message : String(error)
  }
}

function pauseView() {
  paused.value = true
  pausedAtSeq.value = lastSeq.value
}

function resumeView() {
  paused.value = false
  pausedAtSeq.value = 0
  void scrollToBottom()
}

function jumpToLatest() {
  paused.value = false
  pausedAtSeq.value = 0
  autoScroll.value = true
  void scrollToBottom()
}

function onScroll(event: Event) {
  const container = event.target as HTMLElement
  const distance =
    container.scrollHeight - container.scrollTop - container.clientHeight
  autoScroll.value = distance < AUTOSCROLL_THRESHOLD
}

function toggleAutoScroll() {
  autoScroll.value = true
  void scrollToBottom()
}

function clearView() {
  entries.value = []
  resetBanner.value = false
  droppedCount.value = 0
  clientDropped.value = 0
}

async function copyVisible() {
  const text = visibleEntries.value
    .map((entry) => formatLogLine(entry, timezone.value))
    .join('\n')
  try {
    await navigator.clipboard.writeText(text)
    copied.value = true
    if (copyTimer !== null) window.clearTimeout(copyTimer)
    copyTimer = window.setTimeout(() => {
      copied.value = false
    }, 2000)
  } catch {
    copied.value = false
  }
}

function setTimezone(event: Event) {
  const value = (event.target as HTMLSelectElement).value
  const next: Timezone = value === 'local' ? 'local' : 'utc'
  timezone.value = next
  localStorage.setItem('logsTimezone', next)
}

function toggleTrace(seq: number) {
  const next = new Set(expandedTraces.value)
  if (next.has(seq)) next.delete(seq)
  else next.add(seq)
  expandedTraces.value = next
}

onMounted(() => {
  const stored = localStorage.getItem('logsTimezone')
  if (stored === 'utc' || stored === 'local') timezone.value = stored
  getSettings()
    .then((settings) => {
      settingsLevel.value = settings.log_level
    })
    .catch(() => {})
  openStream()
})

onBeforeUnmount(() => {
  stream?.close()
  if (copyTimer !== null) window.clearTimeout(copyTimer)
})
</script>

<template>
  <div class="logs-page">
    <header class="logs-header">
      <div>
        <h1 class="logs-title">{{ t('logs.title') }}</h1>
        <p class="logs-subtitle">{{ t('logs.subtitle') }}</p>
      </div>
      <span
        class="logs-status"
        :class="`logs-status--${status}`"
        data-test="logs-status"
      >
        {{ t(`logs.status.${status}`) }}
      </span>
    </header>

    <div v-if="streamError" class="logs-banner logs-banner--error">
      {{ t('logs.loadError', { message: streamError }) }}
    </div>

    <div v-if="settingsLevel !== 'DEBUG'" class="logs-hint" data-test="logs-hint-level">
      <span>{{ t('logs.captureLevelHint', { level: settingsLevel }) }}</span>
      <router-link to="/settings" class="logs-hint-link">
        {{ t('nav.settings') }}
      </router-link>
    </div>

    <div class="logs-toolbar">
      <label class="logs-field">
        <span class="logs-field-label">{{ t('logs.level') }}</span>
        <select v-model="minLevel" class="logs-select" data-test="logs-filter-level">
          <option v-for="level in LOG_LEVELS" :key="level" :value="level">
            {{ t(`logs.levels.${level}`) }}
          </option>
        </select>
      </label>

      <label class="logs-field">
        <span class="logs-field-label">{{ t('logs.logger') }}</span>
        <select v-model="loggerFilter" class="logs-select" data-test="logs-filter-logger">
          <option value="">{{ t('logs.allLoggers') }}</option>
          <option v-for="logger in loggerOptions" :key="logger" :value="logger">
            {{ logger }}
          </option>
        </select>
      </label>

      <label class="logs-field">
        <span class="logs-field-label">{{ t('logs.jobIdPlaceholder') }}</span>
        <input
          v-model="jobFilter"
          class="logs-input"
          type="text"
          :placeholder="t('logs.jobIdPlaceholder')"
          data-test="logs-filter-job"
        />
      </label>

      <label class="logs-field logs-field--grow">
        <span class="logs-field-label">{{ t('logs.searchPlaceholder') }}</span>
        <input
          v-model="search"
          class="logs-input"
          type="text"
          :placeholder="t('logs.searchPlaceholder')"
          data-test="logs-filter-search"
        />
      </label>

      <div class="logs-actions">
        <button
          v-if="!paused"
          class="btn btn-secondary btn-sm"
          type="button"
          data-test="logs-pause"
          @click="pauseView"
        >
          {{ t('logs.pause') }}
        </button>
        <button
          v-else
          class="btn btn-secondary btn-sm"
          type="button"
          data-test="logs-resume"
          @click="resumeView"
        >
          {{ t('logs.resume') }}
        </button>
        <button
          class="btn btn-secondary btn-sm"
          type="button"
          data-test="logs-autoscroll"
          @click="toggleAutoScroll"
        >
          {{ autoScroll ? t('logs.autoscroll') : t('logs.autoscrollOff') }}
        </button>
        <select
          class="logs-select"
          :value="timezone"
          data-test="logs-timezone"
          @change="setTimezone"
        >
          <option value="utc">{{ t('logs.utc') }}</option>
          <option value="local">{{ t('logs.local') }}</option>
        </select>
        <button
          class="btn btn-secondary btn-sm"
          type="button"
          data-test="logs-copy"
          @click="copyVisible"
        >
          {{ copied ? t('logs.copied') : t('logs.copy') }}
        </button>
        <button
          class="btn btn-secondary btn-sm"
          type="button"
          data-test="logs-clear"
          @click="clearView"
        >
          {{ t('logs.clear') }}
        </button>
      </div>
    </div>

    <div v-if="resetBanner" class="logs-banner" data-test="logs-reset-banner">
      {{ t('logs.reset') }}
    </div>
    <div v-if="droppedCount > 0" class="logs-banner logs-banner--warning" data-test="logs-dropped-banner">
      {{ t('logs.dropped', { count: droppedCount }) }}
    </div>
    <div v-if="clientDropped > 0" class="logs-banner logs-banner--warning" data-test="logs-client-dropped-banner">
      {{ t('logs.clientDropped', { count: clientDropped }) }}
    </div>

    <div class="logs-statusbar">
      <span v-if="paused" class="logs-paused">{{ t('logs.paused') }}</span>
      <span class="logs-history-note">{{ t('logs.historyNote') }}</span>
      <button
        v-if="paused && newCount > 0"
        class="btn btn-primary btn-sm logs-new-count"
        type="button"
        data-test="logs-new-count"
        @click="jumpToLatest"
      >
        {{ t('logs.newRecords', { count: newCount }) }}
      </button>
      <button
        v-if="!autoScroll || paused"
        class="btn btn-secondary btn-sm logs-jump"
        type="button"
        data-test="logs-jump-bottom"
        @click="jumpToLatest"
      >
        {{ t('logs.jumpToLatest') }}
      </button>
    </div>

    <div ref="logContainer" class="logs-stream" @scroll="onScroll">
      <div v-if="visibleEntries.length === 0" class="logs-empty" data-test="logs-empty">
        {{ t('logs.empty') }}
      </div>
      <div
        v-for="entry in visibleEntries"
        :key="entry.seq"
        class="log-row"
        :class="`level-${entry.level.toLowerCase()}`"
        data-test="logs-entry"
      >
        <span class="log-seq">{{ entry.seq }}</span>
        <span class="log-time">{{ formatLogTime(entry.timestamp, timezone) }}</span>
        <span class="log-level">{{ t(`logs.levels.${entry.level}`) }}</span>
        <span class="log-logger">{{ entry.logger }}</span>
        <span v-if="entry.job_id" class="log-job">[job={{ entry.job_id }}]</span>
        <span class="log-message">{{ entry.message }}</span>
        <button
          v-if="entry.exc_text"
          class="log-trace-toggle"
          type="button"
          data-test="logs-trace-toggle"
          @click="toggleTrace(entry.seq)"
        >
          {{ expandedTraces.has(entry.seq) ? '▾' : '▸' }} {{ t('logs.trace') }}
        </button>
        <pre
          v-if="entry.exc_text && expandedTraces.has(entry.seq)"
          class="log-trace"
          data-test="logs-trace"
        >{{ entry.exc_text }}</pre>
      </div>
    </div>
  </div>
</template>

<style scoped>
.logs-page {
  max-width: 1280px;
  margin: 0 auto;
  display: flex;
  flex-direction: column;
  gap: 0.75rem;
}

.logs-header {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 1rem;
}

.logs-title {
  font-size: 1.75rem;
  font-weight: 700;
  margin-bottom: 0.35rem;
}

.logs-subtitle {
  font-size: 0.9rem;
  color: var(--color-muted);
}

.logs-status {
  display: inline-flex;
  align-items: center;
  padding: 0.25rem 0.75rem;
  border-radius: var(--border-radius-full);
  font-size: 0.8rem;
  font-weight: 600;
  white-space: nowrap;
  background: var(--color-card-bg);
  border: 1px solid var(--color-card-border);
  color: var(--color-muted);
}

.logs-status--live {
  color: var(--color-success);
  border-color: var(--color-success);
}

.logs-status--connecting,
.logs-status--reconnecting {
  color: var(--color-warning);
  border-color: var(--color-warning);
}

.logs-status--closed {
  color: var(--color-danger);
  border-color: var(--color-danger);
}

.logs-hint {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 0.35rem;
  padding: 0.5rem 0.75rem;
  border-radius: var(--border-radius);
  background: var(--color-warning-bg);
  border: 1px solid var(--color-warning-border);
  color: var(--color-warning);
  font-size: 0.85rem;
}

.logs-hint-link {
  color: var(--color-warning);
  text-decoration: underline;
}

.logs-toolbar {
  display: flex;
  flex-wrap: wrap;
  align-items: flex-end;
  gap: 0.75rem;
  padding: 0.75rem;
  background: var(--color-card-bg);
  border: 1px solid var(--color-card-border);
  border-radius: var(--border-radius-lg);
  position: sticky;
  top: 0;
  z-index: 2;
}

.logs-field {
  display: flex;
  flex-direction: column;
  gap: 0.25rem;
  min-width: 0;
}

.logs-field--grow {
  flex: 1 1 200px;
}

.logs-field-label {
  font-size: 0.7rem;
  text-transform: uppercase;
  letter-spacing: 0.04em;
  color: var(--color-muted-light);
}

.logs-input,
.logs-select {
  padding: 0.4rem 0.55rem;
  font-size: 0.85rem;
  min-width: 130px;
}

.logs-actions {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 0.5rem;
  margin-left: auto;
}

.logs-banner {
  padding: 0.5rem 0.75rem;
  border-radius: var(--border-radius);
  font-size: 0.85rem;
  background: var(--color-card-bg);
  border: 1px solid var(--color-card-border);
  color: var(--color-muted);
}

.logs-banner--warning {
  background: var(--color-warning-bg);
  border-color: var(--color-warning-border);
  color: var(--color-warning);
}

.logs-banner--error {
  background: var(--color-error-bg);
  border-color: var(--color-error-border);
  color: var(--color-error);
}

.logs-statusbar {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 0.5rem;
  font-size: 0.8rem;
  color: var(--color-muted);
}

.logs-paused {
  padding: 0.15rem 0.5rem;
  border-radius: var(--border-radius-full);
  background: var(--color-warning-bg);
  color: var(--color-warning);
  border: 1px solid var(--color-warning-border);
}

.logs-history-note {
  color: var(--color-muted-light);
}

.logs-new-count,
.logs-jump {
  margin-left: auto;
}

.logs-stream {
  height: 60vh;
  min-height: 320px;
  overflow: auto;
  padding: 0.5rem 0.75rem;
  background: var(--color-body-bg);
  border: 1px solid var(--color-card-border);
  border-radius: var(--border-radius-lg);
  font-family: var(--font-mono);
  font-size: 0.8rem;
  line-height: 1.5;
}

.logs-empty {
  padding: 1rem 0;
  color: var(--color-muted-light);
}

.log-row {
  display: flex;
  flex-wrap: wrap;
  align-items: baseline;
  gap: 0.5rem;
  padding: 0.15rem 0;
  border-bottom: 1px solid rgba(255, 255, 255, 0.03);
  color: var(--color-body-text);
}

.log-seq {
  min-width: 3.5rem;
  text-align: right;
  color: var(--color-muted-light);
  flex-shrink: 0;
}

.log-time {
  color: var(--color-muted-light);
  white-space: nowrap;
  flex-shrink: 0;
}

.log-level {
  min-width: 4.5rem;
  font-weight: 600;
  flex-shrink: 0;
}

.log-logger {
  color: var(--color-primary);
  flex-shrink: 0;
}

.log-job {
  color: var(--color-accent);
  flex-shrink: 0;
}

.log-message {
  flex: 1 1 200px;
  white-space: pre-wrap;
  word-break: break-word;
}

.level-debug {
  color: var(--color-muted-light);
}

.level-debug .log-message {
  color: var(--color-muted);
}

.level-warning,
.level-warning .log-level {
  color: var(--color-warning);
}

.level-error,
.level-error .log-level {
  color: var(--color-danger);
}

.level-critical,
.level-critical .log-level {
  color: var(--color-error);
  font-weight: 700;
}

.log-trace-toggle {
  border: none;
  background: transparent;
  color: var(--color-muted);
  font-family: inherit;
  font-size: 0.75rem;
  cursor: pointer;
  padding: 0;
  text-decoration: underline;
  flex-shrink: 0;
}

.log-trace-toggle:hover {
  color: var(--color-body-text);
}

.log-trace {
  flex-basis: 100%;
  margin: 0.25rem 0 0.5rem;
  padding: 0.5rem 0.75rem;
  background: var(--color-card-bg);
  border: 1px solid var(--color-card-border);
  border-radius: var(--border-radius);
  color: var(--color-muted);
  white-space: pre-wrap;
  word-break: break-word;
  overflow-x: auto;
}
</style>
