import { flushPromises, mount } from '@vue/test-utils'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { ref } from 'vue'

import '@/app/i18n'
import type { Todo } from '@/features/notifications/todo'

const todos = ref<Todo[]>([])
const [run, look, showWindow] = [vi.fn(), vi.fn(), vi.fn(async () => undefined)]
let choose!: (row: string) => void
const empty = () => ({ data: ref([]), byId: ref(new Map()) })
vi.mock('@tanstack/vue-query', () => ({ useQueryClient: () => ({ invalidateQueries: vi.fn() }) }))
vi.mock('@/features/accounts/api', () => ({ useAccounts: empty, useAccountApi: () => ({}) }))
vi.mock('@/features/gateway/api', () => ({ useGateway: empty, useGatewayApps: empty }))
vi.mock('@/features/instances/api', () => ({ useInstances: empty, useInstanceApi: () => ({}) }))
vi.mock('@/features/instances/useLaunch', () => ({ useLaunch: () => ({ launchPool: vi.fn() }) }))
vi.mock('@/features/notifications/todo', () => ({ useTodo: () => ({ items: todos }) }))
vi.mock('@/features/notifications/useTodoActions', () => ({ isQuiet: (what: string) => what.endsWith('_switch'), useTodoActions: () => ({ run, look }) }))
vi.mock('@/features/pools/api', () => ({ usePools: empty, usePoolApi: () => ({}) }))
vi.mock('@/shared/native/desktop', () => ({
  showWindow,
  tray: { fill: async () => undefined },
  onTray: (handlers: { chosen: typeof choose }) => ((choose = handlers.chosen), () => undefined),
}))

const { default: TrayMenu } = await import('./TrayMenu')

describe('a row of the menu', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    mount(TrayMenu, { props: { workspaceId: 'ws' } })
  })

  it('that asks something leads to the question and does not answer it', async () => {
    todos.value = [{ id: 'switch:p', action: 'accept_switch', refs: {}, title: { code: 'x', text: 'x' } } as unknown as Todo]
    choose('todo:switch:p')
    await flushPromises()
    expect(showWindow).toHaveBeenCalled()
    expect([look.mock.calls, run.mock.calls]).toEqual([[[todos.value[0]]], []])
  })

  it('that leads somewhere goes there at once', async () => {
    todos.value = [{ id: 'sign_in:a', action: 'relogin', refs: {}, title: { code: 'x', text: 'x' } } as unknown as Todo]
    choose('todo:sign_in:a')
    await flushPromises()
    expect([look.mock.calls, run.mock.calls]).toEqual([[], [[todos.value[0]]]])
  })
})
