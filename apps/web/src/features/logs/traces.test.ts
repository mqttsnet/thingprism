import { describe, expect, it } from 'vitest'

import type { LogEvent } from './api'
import { eventText, groupActions, normalizeArea, normalizeLevel, stepsOf, summaryOf } from './traces'

let id = 0
const event = (trace_id: string, fields: Partial<LogEvent> = {}): LogEvent =>
  ({ id: String(++id), trace_id, level: 'info', code: 'instance.start', step: null, state: 'ok', text: '启动窗口', params: {}, count: 1, ...fields }) as LogEvent

describe('actions in the log', () => {
  // Newest first, as the server lists them.
  const list = [
    event('b', { step: 'tool', state: 'started' }),
    event('a', { state: 'failed', level: 'error', text: '没启动成功' }),
    event('a', { step: 'tool', state: 'failed', level: 'error' }),
    event('a', { step: 'proxy' }),
    event('c'),
    event('c', { step: 'openai', state: 'failed', level: 'warn' }),
  ]

  it('are one row each, in the order of their newest event', () => {
    expect(groupActions(list).map((r) => r.traceId)).toEqual(['b', 'a', 'c'])
  })

  it('are told by their end, and marked by the worst that happened on the way', () => {
    const [running, failed, went] = groupActions(list)
    expect(running!.event.step).toBe('tool')
    expect(failed!.event.text).toBe('没启动成功')
    expect(went).toMatchObject({ level: 'warn', event: { step: null } })
  })

  it('keep events apart that belong to no action', () => {
    expect(groupActions([event(''), event('')])).toHaveLength(2)
  })
})

describe('the steps of an action', () => {
  it('end where they began; one without an end still runs', () => {
    const events = [
      event('a', { state: 'started' }),
      event('a', { step: 'space', state: 'started' }),
      event('a', { step: 'space', state: 'ok', duration_ms: 12 }),
      event('a', { step: 'attempt', state: 'failed' }),
      event('a', { step: 'attempt', state: 'failed' }),
      event('a', { step: 'open', state: 'started' }),
    ]
    expect(stepsOf(events).map((s) => [s.event.step, s.state])).toEqual([
      ['space', 'ok'],
      ['attempt', 'failed'],
      ['attempt', 'failed'],
      ['open', 'running'],
    ])
    expect(summaryOf(events)?.state).toBe('started')
  })

  it("fall back to the server's words for a code we do not know", () => {
    expect(eventText({ code: 'something.new', step: null, text: '新的事', params: {} })).toBe('新的事')
  })
})

describe('URL filter normalization', () => {
  it('accepts known levels and falls back to info', () => {
    expect(normalizeLevel('warn')).toBe('warn')
    expect(normalizeLevel('error')).toBe('error')
    expect(normalizeLevel('bogus')).toBe('info')
    expect(normalizeLevel(null)).toBe('info')
  })

  it('accepts known areas and falls back to empty', () => {
    expect(normalizeArea('proxy')).toBe('proxy')
    expect(normalizeArea('account')).toBe('account')
    expect(normalizeArea('unknown')).toBe('')
    expect(normalizeArea(undefined)).toBe('')
  })
})
