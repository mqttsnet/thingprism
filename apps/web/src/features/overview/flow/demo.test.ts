import { describe, expect, it } from 'vitest'

import type { AccountRow, PoolRow } from '../rows'
import { buildDemoCues, buildDemoSetup, DEMO_LOOP_MS, DEMO_SOLO_LOOP_MS } from './demo'

const accountRow = (id: string, name: string, stuck = false): AccountRow => ({
  kind: 'account',
  key: `account:${id}`,
  users: [],
  remaining: 80,
  stuck,
  state: { code: stuck ? 'needs_login' : 'ok', tone: stuck ? 'warn' : 'ok' } as never,
  account: {
    id,
    name,
    color: '0',
    logins: [{ account_id: `login-${id}` }],
  } as never,
})

const poolRow = (id: string, name: string): PoolRow => ({
  kind: 'pool',
  key: `pool:${id}`,
  users: [],
  pool: { id, name, members: [] } as never,
  current: { id: 'a1', name: 'Main', color: '1', logins: [{ account_id: 'login-a1' }] } as never,
})

describe('interactive Prism flow demo choreography', () => {
  const labels = { work: 'Work window', gateway: 'Gateway app', chat: 'Web chat' }
  const colorOf = (c: string | null | undefined) => (c ? `#00000${c}` : '#888888')

  it('builds ephemeral preview sources bound to real ready accounts first', () => {
    const setup = buildDemoSetup([accountRow('1', 'Expired', true), accountRow('2', 'Work'), accountRow('3', 'Personal')], labels, colorOf)
    expect(setup).not.toBeNull()
    expect(setup!.targets.map((t) => t.name)).toEqual(['Work', 'Personal'])
    expect(setup!.sources).toHaveLength(2)
    expect(setup!.sources[0]!.account_id).toBe('login-2')
    expect(setup!.sources[1]!.account_id).toBe('login-3')
  })

  it('supports pool rows and single-account workspaces gracefully', () => {
    const setup = buildDemoSetup([poolRow('p1', 'Main pool')], labels, colorOf)
    expect(setup!.targets).toHaveLength(1)
    expect(setup!.sources).toHaveLength(1)
    const solo = buildDemoCues(1, 1)
    expect(solo.durationMs).toBe(DEMO_SOLO_LOOP_MS)
    expect(solo.cues.map((c) => c.action.kind)).toEqual(['request', 'first_output', 'answer'])
  })

  it('choreographs refraction, 429 reroute bounce-back, and account switch swing for 2+ targets', () => {
    const full = buildDemoCues(2, 1)
    expect(full.durationMs).toBe(DEMO_LOOP_MS)
    const kinds = full.cues.map((c) => c.action.kind)
    expect(kinds).toContain('request')
    expect(kinds).toContain('reroute')
    expect(kinds).toContain('switch')
    expect(kinds).toContain('answer')
  })
})
