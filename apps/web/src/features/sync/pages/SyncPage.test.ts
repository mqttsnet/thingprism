import { flushPromises, mount } from '@vue/test-utils'
import { QueryClient, VueQueryPlugin } from '@tanstack/vue-query'
import { createPinia } from 'pinia'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { createMemoryHistory, createRouter } from 'vue-router'

import { useSession } from '@/app/auth/session'
import { i18n } from '@/app/i18n'

import type { Sync } from '../api'
import SyncPage from './SyncPage.vue'

/** Stands in for the server. The client takes `fetch` when it is loaded, so this has to be there before. */
const answers = vi.hoisted(() => {
  const answers = { sync: {} as unknown, status: 200, asked: [] as { path: string; method: string; body: unknown }[], more: {} as Record<string, unknown> }
  const Asked = globalThis.Request
  globalThis.Request = class extends Asked {
    constructor(input: RequestInfo | URL, init?: RequestInit) {
      super(typeof input === 'string' ? new URL(input, 'http://localhost') : input, init)
    }
  }
  globalThis.fetch = async (input) => {
    const request = input as Request
    const path = new URL(request.url).pathname
    const body = await request.json().catch(() => null)
    answers.asked.push({ path, method: request.method, body })
    const found = Object.entries(answers.more).find(([end]) => path.endsWith(end))
    if (found) return Response.json(found[1])
    return Response.json(answers.sync, { status: path.endsWith('/sync') ? answers.status : 200 })
  }
  return answers
})
vi.mock('@/shared/lib/openExternal', () => ({ openExternal: (url: string) => answers.asked.push({ path: url, method: 'OPEN', body: null }) }))

const ON: Sync = {
  state: 'on',
  server: 'https://sync.example.com',
  person: 'Me',
  reason: null,
  synced_at: new Date().toISOString(),
  waiting: false,
  secrets: false,
  recovery_saved: true,
  computers: [
    { id: 'c1', name: 'MacBook', is_this: true, wrote_at: new Date().toISOString() },
    { id: 'c2', name: '书房电脑', is_this: false, wrote_at: null },
  ],
  questions: [],
  conflicts: [],
  meeting: null,
  also_keeps: false,
}

const ME = { id: 'u1', email: 'me@example.com', display_name: 'Me', has_password: true } as NonNullable<ReturnType<typeof useSession>['user']>

async function page(sync: Partial<Sync> | { error: { code: string; message: string } }, { status = 200, link = '', hasPassword = true } = {}) {
  answers.sync = 'error' in sync ? sync : { ...ON, ...sync }
  answers.status = status
  answers.asked = []
  const router = createRouter({
    history: createMemoryHistory(),
    routes: [{ path: '/w/:workspaceId/settings/sync', name: 'settings-sync', component: SyncPage }],
  })
  await router.push(`/w/w1/settings/sync${link ? `?link=${encodeURIComponent(link)}` : ''}`)
  const pinia = createPinia()
  useSession(pinia).user = { ...ME, has_password: hasPassword }
  const wrapper = mount(SyncPage, {
    global: { plugins: [pinia, router, i18n, [VueQueryPlugin, { queryClient: new QueryClient({ defaultOptions: { queries: { retry: false } } }) }]] },
    attachTo: document.body,
  })
  await flushPromises()
  await flushPromises()
  return wrapper
}

afterEach(() => {
  answers.more = {}
  document.body.innerHTML = ''
})

describe('the page of sync', () => {
  it('says before anything begins what goes along and who can read it', async () => {
    const wrapper = await page({ state: 'off', computers: [] })
    expect(wrapper.text()).toContain('代理的密码也在里面')
    expect(wrapper.text()).toContain('服务器和它的管理员都看不到')
    expect(wrapper.findAll('button').filter((b) => b.isVisible())).toHaveLength(1)
  })

  it('sends somebody who typed an address to that server, and asks nothing of it itself', async () => {
    const wrapper = await page({ state: 'off', computers: [] })
    await wrapper.find('input').setValue('sync.example.com')
    await wrapper.find('form').trigger('submit')
    expect(answers.asked.at(-1)).toEqual({ path: 'https://sync.example.com/settings/sync', method: 'OPEN', body: null })
    expect(wrapper.text()).toContain('登录后点「用这台电脑」')
  })

  it('shows whose server a link leads to, and begins only when somebody says so', async () => {
    answers.more = { '/sync/look': { address: 'https://sync.example.com', person: 'Me', encrypted: true, holds: false, asks_computer: false } }
    await page({ state: 'off', computers: [] }, { link: 'https://sync.example.com/connect#sync/K7QF-2M9P-X4TD-9HWC' })
    const sheet = document.querySelector('[role=dialog]')!
    expect(sheet.textContent).toContain('sync.example.com')
    expect(sheet.textContent).toContain('它不能操作这台电脑')
    expect(answers.asked.some((a) => a.path.endsWith('/sync/start'))).toBe(false)
  })

  it('is quiet when all is well', async () => {
    const wrapper = await page({})
    expect(wrapper.find('[data-testid=sync-state]').text()).toContain('已经一致')
    expect(wrapper.find('[data-testid=sync-questions]').exists()).toBe(false)
    expect(wrapper.find('[data-testid=sync-conflicts]').exists()).toBe(false)
    expect(wrapper.findAll('[data-testid=sync-computer]')).toHaveLength(2)
    // This computer leaves with its own button further down.
    expect(wrapper.findAll('[data-testid=sync-computer] button')).toHaveLength(1)
  })

  it('says what is in the way, in words', async () => {
    const reason = { code: 'server_silent', text: '暂时连不上，会一直重试', params: {} }
    const wrapper = await page({ reason, waiting: true })
    expect(wrapper.find('[data-testid=sync-state]').text()).toContain('暂时连不上')
  })

  it('reminds of the recovery code only while there is one computer and nobody has saved it', async () => {
    const one = [ON.computers![0]!]
    expect((await page({ computers: one, recovery_saved: false })).text()).toContain('还没有存好恢复码')
    expect((await page({ computers: one, recovery_saved: true })).text()).not.toContain('还没有存好恢复码')
    expect((await page({ recovery_saved: false })).text()).not.toContain('还没有存好恢复码')
  })

  it('asks about accounts that another computer deleted, and what would be lost', async () => {
    const wrapper = await page({
      questions: [{ id: 'a1', name: '工作号', where: 'there', computer: '书房电脑', since: null, signed_in: true, note: true, otp: false }],
    })
    const asked = wrapper.find('[data-testid=sync-questions]')
    expect(asked.text()).toContain('在「书房电脑」上删掉了，这台还留着')
    expect(asked.text()).toContain('这台还登录着 · 有备注')
    expect(wrapper.find('[data-testid=sync-state]').text()).not.toContain('已经一致')
    await asked.findAll('button')[0]!.trigger('click')
    await flushPromises()
    expect(answers.asked.find((a) => a.path.endsWith('/sync/answers'))?.body).toEqual({ ids: ['a1'], keep: true })
  })

  it('shows both values when two computers changed the same thing', async () => {
    const wrapper = await page({ conflicts: [{ id: 'a1', field: 'note', name: '工作号', now: '月底续费', other: '已经续费' }] })
    const found = wrapper.find('[data-testid=sync-conflicts]')
    expect(found.text()).toContain('「工作号」的备注')
    expect(found.text()).toContain('已经续费')
    await found.findAll('button')[1]!.trigger('click')
    await flushPromises()
    expect(answers.asked.find((a) => a.path.endsWith('/sync/choices'))?.body).toEqual({ id: 'a1', field: 'note', other: true })
  })

  it('takes a new link once the server may have shut this computer out', async () => {
    const at = (code: string, state: Sync['state'] = 'on') => page({ state, reason: { code, text: code, params: {} } })
    expect((await at('server_silent')).find('[data-testid=sync-entry]').exists()).toBe(false)
    expect((await at('sync_stranger', 'stopped')).find('[data-testid=sync-entry]').exists()).toBe(true)
    const view = await at('join_stranger')
    expect(view.find('[data-testid=sync-entry]').exists()).toBe(true)
    expect(view.text()).toContain('再试一次')
  })

  // The owner of a desktop app was asked for none at the first start.
  it.each([
    { door: '添加电脑', path: '/sync/invitations', then: 'https://sync.example.com/connect#sync/K7QF' },
    { door: '也同步 API Key 和两步验证密钥', path: '/sync/secrets', then: '' },
    { door: '重新生成', path: '/sync/recovery', then: 'K7QF' },
  ])('lets somebody without a password choose one on the way: $door', async ({ door, path, then }) => {
    answers.more = {
      '/sync/invitations': { id: 'i1', link: 'https://sync.example.com/connect#sync/K7QF', app_link: '', code: '', expires_at: new Date(Date.now() + 600_000).toISOString() },
      '/invitations/i1': { state: 'waiting', computer: '' },
      '/sync/recovery': { recovery_code: 'K7QF-2M9P' },
      '/api/setup': { required: false },
      '/api/auth/me': ME,
      '/api/workspaces': [],
    }
    const wrapper = await page({}, { hasPassword: false })
    const opener = wrapper.findAll('button, [role=switch]').find((b) => b.text().includes(door) || b.attributes('aria-label') === door)!
    await opener.trigger('click')
    const inside = (selector: string) => [...document.querySelectorAll<HTMLElement>(`[role=dialog] ${selector}`)]
    const press = async (button: HTMLElement) => {
      button.click()
      await flushPromises()
      await flushPromises()
    }
    const type = async (input: HTMLElement, text: string) => {
      ;(input as HTMLInputElement).value = text
      input.dispatchEvent(new Event('input'))
      await flushPromises()
    }
    // There is nothing to type into and nothing to send, but a way on.
    expect(inside('input')).toHaveLength(0)
    expect((inside('button[type=submit]')[0] as HTMLButtonElement).disabled).toBe(true)
    await press(inside('[data-testid=no-password] button')[0]!)
    for (const [n, text] of ['me@example.com', 'a long new password', 'a long new password'].entries()) await type(inside('#tp-password input')[n]!, text)
    await press(inside('button[form=tp-password]')[0]!)
    expect(answers.asked.find((a) => a.path === '/api/auth/password')?.body).toEqual({ email: 'me@example.com', new_password: 'a long new password' })

    // The same sheet is still there and goes on.
    expect(inside('[data-testid=no-password]')).toHaveLength(0)
    await type(inside('input[type=password]')[0]!, 'a long new password')
    await press(inside('button[type=submit]')[0]!)
    expect(answers.asked.find((a) => a.path.endsWith(path))?.body).toMatchObject({ my_password: 'a long new password' })
    expect(document.body.textContent).toContain(then)
  })

  it('on a server is about what that server keeps', async () => {
    answers.more = { '/api/vault': { allowed: true, computers: 2, size: 18_000, changed_at: new Date().toISOString() } }
    const wrapper = await page({ error: { code: 'sync_is_server', message: '这是一台服务器' } }, { status: 409 })
    expect(wrapper.text()).toContain('用这台电脑')
    expect(wrapper.find('[data-testid=vault-kept]').text()).toContain('2 台电脑在同步')
  })
})
