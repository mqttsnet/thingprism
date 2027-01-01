import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { effectScope, nextTick, ref } from 'vue'

import { searchOf, STEP, useHistoryFilter } from './history'

vi.mock('@/features/devices/api', () => ({
  useDevices: () => ({
    data: ref([
      { id: 'd1', name: 'Mac', tools: [{ provider: 'claude' }, { provider: 'codex' }] },
      { id: 'd2', name: '书房', tools: [{ provider: 'claude' }] },
    ]),
  }),
}))
vi.mock('@/features/accounts/vendors', () => ({
  useVendors: () => ({
    providers: ref([
      { id: 'claude', name: 'Claude Code', use: 'work' },
      { id: 'codex', name: 'Codex', use: 'work' },
      { id: 'grok', name: 'Grok', use: 'work' },
    ]),
    providerIcon: (id: string) => id,
  }),
}))

describe('looking for an earlier conversation', () => {
  beforeEach(() => void vi.useFakeTimers())
  afterEach(() => void vi.useRealTimers())
  const use = () => effectScope().run(() => useHistoryFilter())!

  it('asks for nothing that was not chosen', () => {
    expect(searchOf({ text: '  ', tool: '', device: '', limit: STEP })).toEqual({ q: undefined, provider: undefined, device_id: undefined, limit: STEP })
  })

  it('waits for the next letter, and clears at once', async () => {
    const { filter, search, active, clear } = use()
    filter.text = '登'
    await nextTick()
    filter.text = '登录'
    await nextTick()
    expect([search.value.q, active.value]).toEqual([undefined, true])
    vi.advanceTimersByTime(250)
    expect(search.value.q).toBe('登录')
    clear()
    await nextTick()
    vi.advanceTimersByTime(0)
    expect([search.value.q, active.value]).toEqual([undefined, false])
  })

  it('begins with the newest again when something else is looked for', async () => {
    const { filter, search } = use()
    filter.limit = STEP * 3
    filter.tool = 'codex'
    await nextTick()
    expect(search.value).toMatchObject({ provider: 'codex', limit: STEP })
  })

  it('offers the tools and computers there are', () => {
    const { groups } = use()
    expect(groups.value.map((g) => g.options.map((o) => o.value))).toEqual([
      ['', 'claude', 'codex'],
      ['', 'd1', 'd2'],
    ])
  })
})
