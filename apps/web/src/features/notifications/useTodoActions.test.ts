import { flushPromises, mount } from '@vue/test-utils'
import { QueryClient, VueQueryPlugin } from '@tanstack/vue-query'
import { createPinia } from 'pinia'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { defineComponent } from 'vue'
import { createMemoryHistory, createRouter } from 'vue-router'

import '@/app/i18n'
import { ApiError } from '@/shared/api/client'
import { currentToast, dismissToast } from '@/shared/ui/toast'

import type { Todo } from './todo'

const answer = vi.fn<(id: string, yes: boolean) => Promise<unknown>>()
vi.mock('@/features/pools/api', () => ({ usePoolApi: () => ({ answerSuggestion: (id: string, yes: boolean) => answer(id, yes) }) }))
const windows = vi.fn(async () => [] as unknown[])
const focus = vi.fn(async () => undefined)
vi.mock('@/features/instances/api', () => ({ fetchInstances: () => windows(), useInstanceApi: () => ({ focus }) }))
const openTerminal = vi.fn()
vi.mock('@/features/terminal/useTerminal', () => ({ useTerminal: () => ({ open: openTerminal }) }))
const keep = vi.fn(async () => undefined)
vi.mock('@/features/instances/useWindowActions', () => ({ useWindowActions: () => ({ keep }) }))
vi.mock('@/features/accounts/signInFlow', () => ({ useSignInFlow: () => ({ open: vi.fn() }) }))
vi.mock('@/features/transfer/transferFlow', () => ({ useTransferFlow: () => ({ openMove: vi.fn() }) }))

const { useTodoActions } = await import('./useTodoActions')

const question = {
  id: 'switch:p', kind: 'switch', action: 'accept_switch',
  refs: { pool_id: 'p', account_id: 'a' },
  card: { kind: 'account', name: '公司', line: { code: 'line_left', text: '还剩 12%' }, actions: [{ do: 'accept_switch', name: '个人' }, { do: 'decline_switch', name: '' }] },
  title: { code: 'note_switch_question', text: '' },
} as Todo

async function actions() {
  const page = { template: '<div />' }
  const router = createRouter({ history: createMemoryHistory(), routes: [{ path: '/w/:workspaceId/:rest(.*)*', component: page }] })
  await router.push('/w/ws/overview')
  let found!: ReturnType<typeof useTodoActions>
  const Host = defineComponent({ setup: () => ((found = useTodoActions()), () => null) })
  mount(Host, { global: { plugins: [router, createPinia(), [VueQueryPlugin, { queryClient: new QueryClient() }]] } })
  return { ...found, router }
}

describe('a button of a notification', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    dismissToast()
  })

  it('does it once, however often it is pressed', async () => {
    let done!: () => void
    answer.mockReturnValueOnce(new Promise<void>((resolve) => (done = resolve)))
    const { run } = await actions()
    void run(question)
    void run(question)
    void run(question, 'decline_switch')
    done()
    await flushPromises()
    expect(answer.mock.calls).toEqual([['p', true]])
    expect(currentToast.value).toMatchObject({ tone: 'done', text: '正在换号' })
  })

  it('takes a no for a no', async () => {
    answer.mockResolvedValueOnce(undefined)
    const { run } = await actions()
    await run(question, 'decline_switch')
    expect(answer.mock.calls).toEqual([['p', false]])
  })

  it('says quietly that somebody was faster, here or at another computer', async () => {
    answer.mockRejectedValueOnce(new ApiError(404, 'pool_suggestion_gone', '这个建议已经过去了'))
    const { run, follow } = await actions()
    await run(question)
    expect(currentToast.value).toMatchObject({ tone: 'plain', text: '已经处理过了' })
    dismissToast()
    // Pressed in a system notification that was still there after the question had been answered.
    await follow({ link: '/w/ws/pools?id=p', about: 'p' }, 'accept_switch')
    expect(currentToast.value).toMatchObject({ tone: 'plain', text: '已经处理过了' })
    expect(answer).toHaveBeenCalledTimes(1)
  })

  it('leads to the thing, and to its page when it cannot be shown', async () => {
    const { follow, router } = await actions()
    windows.mockResolvedValueOnce([{ id: 'w', screen: true }])
    await follow({ link: '/w/ws/work?id=w', about: 'w' }, 'see_result')
    expect(openTerminal).toHaveBeenCalledWith({ id: 'w', screen: true })
    windows.mockResolvedValueOnce([{ id: 'w', temporary: true }])
    await follow({ link: '/w/ws/work?id=w', about: 'w' }, 'keep_files')
    expect(keep).toHaveBeenCalledTimes(1)
    windows.mockResolvedValueOnce([])
    await follow({ link: '/w/ws/work?id=w', about: 'w' }, 'see_result')
    await flushPromises()
    expect(router.currentRoute.value.fullPath).toBe('/w/ws/work?id=w')
  })
})
