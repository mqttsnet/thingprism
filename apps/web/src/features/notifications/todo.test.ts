import { describe, expect, it } from 'vitest'

import { applyLanguage } from '@/shared/i18n/text'

import { todoDetail, type Todo } from './todo'
import { placeOf } from './useTodoActions'

const NOW = new Date('2026-12-27T10:05:00Z')

function item(fields: Partial<Todo>): Todo {
  return {
    id: 'x',
    kind: 'waiting',
    card: { kind: 'window', name: '商城后端', line: { code: 'line_waiting', text: '停下来等你批准，批准后接着做' }, actions: [{ do: 'approve', name: '' }] },
    title: { code: 'todo_waiting', text: '「商城后端」等你批准', params: { name: '商城后端' } },
    detail: null,
    refs: { account_id: 'a', pool_id: 'p', instance_id: 'w', proxy_id: 'x', device_id: null, move_id: null },
    provider: 'codex',
    action: 'approve',
    since: '2026-12-27T10:00:00Z',
    ...fields,
  }
}

describe('what is to be done', () => {
  it('says which tool waits and for how long', () => {
    expect(todoDetail(item({}), 'Codex', NOW)).toBe('Codex · 等了 5 分钟')
    const elsewhere = { code: 'todo_on_computer', text: '在「公司 Mac」上', params: { device: '公司 Mac' } }
    expect(todoDetail(item({ detail: elsewhere, since: null }), 'Codex', NOW)).toBe('Codex · 在「公司 Mac」上')
    applyLanguage('en')
    expect(todoDetail(item({ detail: elsewhere }), 'Codex', NOW)).toBe('Codex · On “公司 Mac” · waiting for 5 min')
  })

  it('says how long only where somebody waits', () => {
    expect(todoDetail(item({ kind: 'switch' }), '', NOW)).toBe('')
  })

  it('leads to the thing it is about', () => {
    const refs = { account_id: 'a', pool_id: null, instance_id: null, proxy_id: null, device_id: null, move_id: null }
    const places = (['waiting', 'switch', 'proxy'] as const).map((kind) => placeOf(item({ kind })))
    places.push(placeOf(item({ kind: 'sign_in', refs })), placeOf(item({ kind: 'expiring', refs })), placeOf(item({ kind: 'expiring' })))
    expect(places).toEqual([
      { name: 'instances', id: 'w' },
      { name: 'pools', id: 'p' },
      { name: 'proxies', id: 'x' },
      { name: 'accounts', id: 'a' },
      { name: 'accounts', id: 'a' },
      { name: 'proxies', id: 'x' },
    ])
  })
})
