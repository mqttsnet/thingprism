import { describe, expect, it } from 'vitest'

import type { Account } from '@/features/accounts/api'
import type { WebView } from '@/features/chat/api'

import type { Instance } from './api'
import { accountsInUse } from './inUse'

const window = (id: string, state: string, active: string | null, own: string | null = null) =>
  ({ id, state, active_account_id: active, account_id: own }) as unknown as Instance
const chatView = (id: string, accountId: string, state: WebView['state']) =>
  ({ id, account_id: accountId, state, title: 'Chat' }) as unknown as WebView
const account = (id: string) => ({ id, logins: [{ account_id: id }] }) as unknown as Account

describe('accounts in use', () => {
  const accounts = new Map([
    ['a', account('a')],
    ['b', account('b')],
  ])

  it('are those with an open window, once each with all their windows', () => {
    const windows = [window('1', 'running', 'b'), window('2', 'stopped', 'a'), window('3', 'waiting', 'b'), window('4', 'launching', null, 'a')]
    expect(accountsInUse(windows, accounts).map((x) => [x.id, x.windows.map((w) => w.id)])).toEqual([
      ['b', ['1', '3']],
      ['a', ['4']],
    ])
  })

  it('merges open chat sessions and deduplicates accounts that also have running windows', () => {
    const windows = [window('1', 'running', 'a')]
    const views = [chatView('v1', 'a', 'open'), chatView('v2', 'b', 'open'), chatView('v3', 'b', 'closed')]
    const entries = accountsInUse(windows, accounts, views)
    expect(entries.map((x) => [x.id, x.windows.length, x.chatView?.id ?? null])).toEqual([
      ['a', 1, 'v1'],
      ['b', 0, 'v2'],
    ])
  })

  it('leave out what is gone', () => {
    expect(accountsInUse([window('1', 'running', 'gone'), window('2', 'running', null)], accounts)).toEqual([])
  })
})
