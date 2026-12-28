import { beforeEach, describe, expect, it, vi } from 'vitest'
import { ref } from 'vue'

import type { Proxy } from './api'
import { useProxyActions } from './useProxyActions'

const said: string[] = []
const answers: (string | null)[] = []
const proxy = (id: string) => ({ id, name: id.toUpperCase(), state: 'ok', latency_ms: 10, exit: null }) as unknown as Proxy
const list = [proxy('a'), proxy('b')]
const accounts = ref<{ id: string; proxy_id: string }[]>([])
const settings = ref<{ default_proxy_id: string | null }>({ default_proxy_id: null })
let refuses = false
let atTheEnd: () => void = () => undefined

vi.mock('@/features/accounts/api', () => ({ useAccounts: () => ({ data: accounts }), useAccountApi: () => ({ batch: () => Promise.resolve(void said.push('batch')) }) }))
vi.mock('@/shared/ui/dialogs', () => ({ choose: ({ title }: { title: string }) => (said.push(title), Promise.resolve(answers.shift() ?? null)), askText: vi.fn() }))
vi.mock('@/shared/ui/toast', () => ({ toastDone: vi.fn(), toastError: vi.fn(), toastUndo: (_: string, { commit }: { commit: () => void }) => (atTheEnd = commit) }))
vi.mock('@/shared/api/attempt', () => ({ attempt: (work: Promise<unknown>) => work.then((value) => ({ value }), () => null) }))
vi.mock('./api', () => ({
  useProxies: () => ({ data: ref(list), byId: ref(new Map(list.map((p) => [p.id, p]))) }),
  useProxySettings: () => ({ data: settings }),
  useProxyApi: () => ({
    hide: () => (said.push('hide'), () => said.push('back')),
    saveSettings: ({ default_proxy_id: id }: { default_proxy_id: string | null }) => Promise.resolve(void said.push(`default ${id}`)),
    remove: (id: string, to?: string) => (said.push(`delete ${id} → ${to}`), refuses ? Promise.reject(new Error('no')) : Promise.resolve()),
  }),
}))

const QUESTIONS = /默认|账号/
const changes = () => said.filter((x) => !QUESTIONS.test(x))
const asked = () => said.filter((x) => QUESTIONS.test(x)).length

beforeEach(() => {
  said.length = answers.length = 0
  accounts.value = []
  settings.value = { default_proxy_id: null }
  refuses = false
})

describe('removing a proxy', () => {
  it('moves its accounts and deletes it in one step', async () => {
    accounts.value = [{ id: '1', proxy_id: 'a' }]
    for (const way of ['b', 'pause', 'direct']) {
      said.length = 0
      answers.push(way)
      expect(await useProxyActions().remove(list[0]!)).toBe(true)
      expect(changes()).toEqual([`delete a → ${way}`])
    }
  })

  it('asks for another default before anything changes', async () => {
    settings.value = { default_proxy_id: 'a' }
    accounts.value = [{ id: '1', proxy_id: 'a' }]
    answers.push('direct', 'pause')
    expect(await useProxyActions().remove(list[0]!)).toBe(true)
    expect(asked()).toBe(2)
    expect(changes()).toEqual(['default null', 'delete a → pause'])
  })

  it('asks only that when no account uses it', async () => {
    settings.value = { default_proxy_id: 'a' }
    answers.push('b')
    expect(await useProxyActions().remove(list[0]!)).toBe(true)
    expect(asked()).toBe(1)
    expect(changes()).toEqual(['default b', 'delete a → undefined'])
  })

  it('changes nothing when a question is left open', async () => {
    settings.value = { default_proxy_id: 'a' }
    accounts.value = [{ id: '1', proxy_id: 'a' }]
    expect(await useProxyActions().remove(list[0]!)).toBe(false)
    answers.push('b')
    expect(await useProxyActions().remove(list[0]!)).toBe(false)
    expect(changes()).toEqual([])
  })

  it('puts it back into the list when the server refuses', async () => {
    refuses = true
    expect(await useProxyActions().remove(list[0]!)).toBe(true)
    atTheEnd()
    await vi.waitFor(() => expect(changes()).toEqual(['hide', 'delete a → undefined', 'back']))
  })
})
