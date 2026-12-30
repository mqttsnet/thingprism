import { reasonText } from '@/shared/i18n/reasons'
import type { Tone } from '@/shared/ui/StatusDot.vue'

import type { Area, Level, LogEvent } from './api'

/** The log keeps every step; people read actions. One action is all events with the same trace. */
export interface ActionRow {
  traceId: string
  /** What stands for the action: how it ended, or its newest event while it runs. */
  event: LogEvent
  /** The worst of its events: a step that failed counts even when the action went on. */
  level: Level
  count: number
}

const WORSE: Record<Level, number> = { info: 0, warn: 1, error: 2 }
export const LEVEL_TONES: Record<Level, Tone> = { info: 'ok', warn: 'warn', error: 'error' }

/** `events` newest first, as the server lists them; actions come out in the same order. */
export function groupActions(events: readonly LogEvent[]): ActionRow[] {
  const rows = new Map<string, ActionRow>()
  for (const event of events) {
    const key = event.trace_id || event.id
    const row = rows.get(key)
    if (!row) {
      rows.set(key, { traceId: event.trace_id, event, level: event.level, count: event.count })
      continue
    }
    if (WORSE[event.level] > WORSE[row.level]) row.level = event.level
    // The newest event of the action itself says more than one of its steps.
    if (row.event.step && !event.step) Object.assign(row, { event, count: event.count })
  }
  return [...rows.values()]
}

export type StepState = 'ok' | 'failed' | 'running'
export interface Step {
  key: string
  event: LogEvent
  state: StepState
}

/** The steps of one action in order; one that began and has not ended yet is still running. */
export function stepsOf(events: readonly LogEvent[]): Step[] {
  const steps: Step[] = []
  for (const event of events) {
    if (!event.step) continue
    const state: StepState = event.state === 'failed' ? 'failed' : event.state === 'started' ? 'running' : 'ok'
    const open = steps.find((s) => s.event.step === event.step && s.state === 'running')
    if (open && state !== 'running') Object.assign(open, { event, state })
    else steps.push({ key: event.id, event, state })
  }
  return steps
}

/** What stands for a whole trace, given all its events in order. */
export function summaryOf(events: readonly LogEvent[]): LogEvent | undefined {
  return events.filter((e) => !e.step).at(-1) ?? events.at(-1)
}

/** What happened, in the interface language; the server's own sentence when we have no words for it. */
export function eventText(event: Pick<LogEvent, 'code' | 'step' | 'text' | 'params'>): string {
  return reasonText({ code: event.step ? `step/${event.step}` : event.code, text: event.text, params: event.params })
}

export const AREAS: Partial<Record<Area, { icon: string; label: string }>> = {
  instance: { icon: 'run', label: 'nav.work' },
  pool: { icon: 'pool', label: 'nav.pools' },
  proxy: { icon: 'globe', label: 'nav.proxies' },
  account: { icon: 'users', label: 'nav.accounts' },
  sign_in: { icon: 'key', label: 'logs.signIn' },
  web: { icon: 'chat', label: 'logs.chat' },
  gateway: { icon: 'gate', label: 'nav.gateway' },
  toolkit: { icon: 'star', label: 'nav.toolkit' },
  device: { icon: 'pc', label: 'nav.devices' },
}
export const areaOf = (area: Area) => AREAS[area] ?? { icon: 'server', label: 'logs.system' }

const LEVELS: readonly Level[] = ['info', 'warn', 'error']

/** Validate a URL query value for `level`, falling back to `info`. */
export function normalizeLevel(value: string | null | undefined): Level {
  return value && (LEVELS as readonly string[]).includes(value) ? (value as Level) : 'info'
}

/** Validate a URL query value for `area`, falling back to empty (all areas). */
export function normalizeArea(value: string | null | undefined): Area | '' {
  return value && value in AREAS ? (value as Area) : ''
}
