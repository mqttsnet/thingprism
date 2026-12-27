import { describe, expect, it, vi } from 'vitest'

import { useAccountRights } from './useAccountRights'

const permissions = vi.hoisted(() => new Set<string>())
vi.mock('@/app/useWorkspace', () => ({ useWorkspace: () => ({ allowed: (key: string) => permissions.has(key) }) }))

function rightsWith(...keys: string[]) {
  permissions.clear()
  for (const key of keys) permissions.add(key)
  return useAccountRights()
}

describe('who may change an account', () => {
  it('is its person for a sign-in, and who manages accounts for a key', () => {
    const member = rightsWith('accounts.use')
    expect([member.mayChange({ kind: 'tool' }), member.mayChange({ kind: 'web' }), member.mayChange({ kind: 'api' })]).toEqual([true, true, false])
    expect(rightsWith('accounts.use', 'accounts.manage').mayChange({ kind: 'api' })).toBe(true)
  })

  it('is nobody who only looks', () => {
    expect(rightsWith().mayChange({ kind: 'tool' })).toBe(false)
  })
})
