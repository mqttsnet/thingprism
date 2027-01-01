import { flushPromises, mount } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { computed, defineComponent } from 'vue'

import { applyLanguage } from '@/shared/i18n/text'

import type { NotificationItem } from './api'
import type { Card } from './faces'

const NOW = new Date(2027, 0, 1, 14, 6)
const vendors = { anthropic: { name: 'Claude', icon: 'claude' }, openai: { name: 'OpenAI', icon: 'openai' } } as Record<string, { name: string; icon: string }>
vi.mock('@/features/accounts/vendors', () => ({
  useVendors: () => ({
    providerById: computed(() => new Map([['claude', { vendor_id: 'anthropic' }], ['codex', { vendor_id: 'openai' }]])),
    vendorIcon: (id: string) => vendors[id]?.icon,
    vendorLabel: (id: string) => vendors[id]?.name ?? id,
  }),
}))

const { actionText, useFaces } = await import('./faces')

function faces() {
  let found!: ReturnType<typeof useFaces>
  mount(defineComponent({ setup: () => ((found = useFaces()), () => null) }))
  return found
}

function told(card: Card | null, more: Partial<NotificationItem> = {}): NotificationItem {
  return {
    id: 'n', category: 'quota_low', level: 'warning', card, link: '', ref_id: null, matter: null, read: false, created_at: NOW.toISOString(),
    title: '「公司」只剩 12%', title_reason: { code: 'note_quota_low', text: '「公司」只剩 12%', params: { name: '公司', left: 12 } }, detail: '', detail_reason: null,
    ...more,
  }
}
const line = (code: string, text: string, params = {}) => ({ code, text, params })

describe('how a notification looks', () => {
  beforeEach(async () => {
    setActivePinia(createPinia())
    await flushPromises()
  })

  it('names the window, and whose account it works with', () => {
    const card: Card = { kind: 'window', name: '手机端', account: '主力', provider: 'claude', color: '4', line: line('line_waiting', '停下来等你批准，批准后接着做') }
    const face = faces().ofNotification(told(card, { category: 'waiting' }), { now: NOW })
    expect(face).toMatchObject({ title: '手机端', whose: '主力 · Claude', text: '停下来等你批准，批准后接着做', icon: 'claude' })
    expect(face.dot).toMatch(/^#/)
    expect(face.tint, 'a logo needs no colour of its own').toBeUndefined()
    applyLanguage('en')
    expect(faces().ofNotification(told(card), { now: NOW }).text).toBe('Waiting for your approval, then carries on')
  })

  it('says a name once', () => {
    const card: Card = { kind: 'account', name: 'Claude', provider: 'claude', line: line('line_quota_back', '额度恢复了，现在就能接着用') }
    expect(faces().ofNotification(told(card), { now: NOW }).whose).toBeUndefined()
  })

  it('has a sign for what has no logo, and words for what has no name', () => {
    const proxy: Card = { kind: 'proxy', name: '洛杉矶 2', line: line('line_proxy_down', '连不上，3 个账号先停着，不会直连', { count: 3 }) }
    expect(faces().ofNotification(told(proxy, { category: 'proxy_problem' }), { now: NOW })).toMatchObject({ title: '洛杉矶 2', whose: '代理', icon: 'globe', tint: 'bad' })
    const own: Card = { kind: 'usage', name: '', left: 20, line: line('line_month_near', '这个月用了 80%，用完要等下个月 1 日', { percent: 80 }) }
    expect(faces().ofNotification(told(own, { category: 'member_limit' }), { now: NOW })).toMatchObject({ title: '你的用量', whose: undefined, left: 20 })
    const server: Card = { kind: 'computer', name: '@this_server', line: line('line_computer_lost', '连不上了，上面还开着 1 个窗口', { count: 1 }) }
    expect(faces().ofNotification(told(server), { now: NOW }).title).toBe('这台服务器')
  })

  it('shows one from before by its sentence', () => {
    const old = told(null, { detail: '5 小时额度剩 12%，低于 15%' })
    expect(faces().ofNotification(old, { now: NOW })).toEqual({ title: '「公司」只剩 12%', text: '5 小时额度剩 12%，低于 15%', icon: 'chart', tint: 'wait' })
  })

  it('still looks right for a vendor this page does not know', () => {
    const card: Card = { kind: 'account', name: '公司', provider: 'from_tomorrow', line: line('line_left', '还剩 12%', { left: 12 }) }
    expect(faces().ofNotification(told(card), { now: NOW })).toMatchObject({ title: '公司', whose: undefined, icon: 'chart', tint: 'wait' })
  })

  it('says on a button what it does it with', () => {
    expect(actionText({ do: 'accept_switch', name: '个人' })).toBe('换成「个人」')
    expect(actionText({ do: 'relogin', name: '' })).toBe('重新登录')
    applyLanguage('en')
    expect(actionText({ do: 'accept_switch', name: '个人' })).toBe('Use “个人”')
  })
})
