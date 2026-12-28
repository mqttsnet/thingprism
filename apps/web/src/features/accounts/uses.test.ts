import { describe, expect, it } from 'vitest'

import type { Account, Login } from './api'
import { missingUses, shownLogins } from './uses'
import type { Provider } from './vendors'

const login = (use: Login['use'], status: Login['status'] = 'ok'): Login => ({ use, status, provider: use }) as Login
const account = (logins: Login[], fields: Partial<Account> = {}) => ({ kind: 'tool', status: 'ok', logins, ...fields }) as Account
const both = { work: { id: 'w' } as Provider, chat: { id: 'c' } as Provider }

describe('what an account is used for', () => {
  it('follows its logins: work before chat, whichever came first', () => {
    expect(shownLogins(account([login('chat'), login('work')])).map((l) => l.use)).toEqual(['work', 'chat'])
    expect(shownLogins(account([login('chat')])).map((l) => l.use)).toEqual(['chat'])
  })

  it('has nothing to press while it is off, and for a key that works', () => {
    expect(shownLogins(account([login('work')], { status: 'paused' }))).toEqual([])
    expect(shownLogins(account([login('gateway')], { kind: 'api' }))).toEqual([])
    expect(shownLogins(account([login('gateway', 'needs_login')], { kind: 'api' }))).toHaveLength(1)
  })

  it('offers the other use only where the vendor has it', () => {
    expect(missingUses(account([login('chat')]), both)).toEqual(['work'])
    expect(missingUses(account([login('work')]), both)).toEqual(['chat'])
    expect(missingUses(account([login('work'), login('chat')]), both)).toEqual([])
    expect(missingUses(account([login('work')]), { work: both.work })).toEqual([])
    expect(missingUses(account([login('gateway')], { kind: 'api' }), both)).toEqual([])
  })
})
