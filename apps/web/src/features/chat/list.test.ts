import { describe, expect, it } from 'vitest'

import type { Account } from '@/features/accounts/api'

import { chatGroups, chatShortcut, findRow, initial, inOrder, reorderTabIds, shortcutIndex } from './list'

const account = (id: string, vendor: string, uses: string[], more: Partial<Account> = {}) =>
  ({
    id,
    vendor_id: vendor,
    status: 'ok',
    logins: uses.map((use) => ({ account_id: `${id}-${use}`, use })),
    ...more,
  }) as unknown as Account

const VENDORS = [
  { id: 'one', name: 'One', icon: 'one' },
  { id: 'two', name: 'Two', icon: 'two' },
  { id: 'none', name: 'None', icon: 'none' },
]

describe('the list of chats', () => {
  const accounts = [account('a', 'two', ['work', 'chat']), account('b', 'one', ['chat']), account('c', 'one', ['work']), account('d', 'two', ['chat'], { status: 'paused' })]
  const groups = chatGroups(accounts, VENDORS)

  it('has accounts with a chat login only, by vendor in their order', () => {
    expect(groups.map((g) => [g.vendor.id, g.rows.map((r) => r.account.id)])).toEqual([
      ['one', ['b']],
      ['two', ['a']],
    ])
    expect(inOrder(groups).map((r) => r.login.account_id)).toEqual(['b-chat', 'a-chat'])
  })

  it('is found by the account or any of its logins', () => {
    const rows = inOrder(groups)
    expect(findRow(rows, 'a')?.login.account_id).toBe('a-chat')
    expect(findRow(rows, 'a-work')?.account.id).toBe('a')
    expect(findRow(rows, 'c')).toBeUndefined()
    expect(findRow(rows, null)).toBeUndefined()
  })
})

describe('shortcuts', () => {
  const key = (name: string, more = {}) => shortcutIndex({ metaKey: true, ctrlKey: false, altKey: false, shiftKey: false, key: name, ...more })

  it('are ⌘ or Ctrl with a digit from 1', () => {
    expect([key('1'), key('9'), key('1', { metaKey: false, ctrlKey: true })]).toEqual([0, 8, 0])
    expect([key('0'), key('a'), key('1', { metaKey: false }), key('1', { shiftKey: true })]).toEqual([null, null, null, null])
  })

  it('handles browser tab cycling, back/forward and close-tab shortcuts', () => {
    const base = { metaKey: false, ctrlKey: false, altKey: false, shiftKey: false }
    expect(chatShortcut({ ...base, ctrlKey: true, key: 'Tab' })).toEqual({ kind: 'tabDelta', delta: 1 })
    expect(chatShortcut({ ...base, ctrlKey: true, shiftKey: true, key: 'Tab' })).toEqual({ kind: 'tabDelta', delta: -1 })
    expect(chatShortcut({ ...base, altKey: true, key: 'ArrowLeft' })).toEqual({ kind: 'nav', action: 'back' })
    expect(chatShortcut({ ...base, metaKey: true, key: ']' })).toEqual({ kind: 'nav', action: 'forward' })
    expect(chatShortcut({ ...base, altKey: true, key: 'w' })).toEqual({ kind: 'closeTab' })
    expect(chatShortcut({ ...base, metaKey: true, key: 'w' }, { inDesktop: false })).toBeNull()
    expect(chatShortcut({ ...base, metaKey: true, key: 'w' }, { inDesktop: true })).toEqual({ kind: 'closeTab' })
  })
})

describe('the letter of an account', () => {
  it('skips the name of its vendor', () => {
    expect(initial('Muse 工作', 'Muse')).toBe('工')
    expect(initial('Muse', 'Muse')).toBe('M')
    expect(initial('home', 'Muse')).toBe('H')
    expect(initial('🙂 fun', 'Muse')).toBe('🙂')
  })
})

describe('reordering chat tabs', () => {
  it('moves the dragged tab to the target slot without dropping tabs', () => {
    expect(reorderTabIds(['v1', 'v2', 'v3'], 'v3', 'v1')).toEqual(['v3', 'v1', 'v2'])
    expect(reorderTabIds(['v1', 'v2', 'v3'], 'v1', 'v3')).toEqual(['v2', 'v3', 'v1'])
    expect(reorderTabIds(['v1', 'v2'], 'v1', 'v1')).toEqual(['v1', 'v2'])
    expect(reorderTabIds(['v1', 'v2'], 'missing', 'v1')).toEqual(['v1', 'v2'])
  })
})
