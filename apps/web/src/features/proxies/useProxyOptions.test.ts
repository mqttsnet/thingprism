import { describe, expect, it } from 'vitest'

import type { Proxy } from './api'
import { proxyOption } from './useProxyOptions'

const proxy = (fields: Partial<Proxy>): Proxy =>
  ({ id: 'a', name: '东京 1', state: 'ok', latency_ms: 86, exit: { country: 'JP', city: null, timezone: null }, pending_exit: null, backup_id: null, ...fields }) as unknown as Proxy

describe('a proxy to choose', () => {
  it('says where it comes out, whether it works and how fast it is', () => {
    expect(proxyOption(proxy({}))).toMatchObject({ value: 'a', label: '东京 1', hint: '日本', flag: 'JP', tone: 'ok', note: '正常 · 86 ms', disabled: false })
  })

  it('is shown, and cannot be chosen, while nothing gets through', () => {
    expect(proxyOption(proxy({ state: 'down' }))).toMatchObject({ tone: 'warn', note: '连不上', disabled: true })
    expect(proxyOption(proxy({ state: 'down', backup_id: 'b' })).disabled, 'another one stands in for it').toBe(false)
  })

  it('has no flag before it was checked', () => {
    const fresh = proxyOption(proxy({ state: 'unknown', exit: null, latency_ms: null }))
    expect(fresh).toMatchObject({ icon: 'globe', note: '还没检测' })
    expect(fresh.flag).toBeUndefined()
  })
})
