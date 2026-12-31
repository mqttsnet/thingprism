import { flushPromises, mount } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { ref } from 'vue'

import '@/app/i18n'
import type { NoticeClick, SystemNotice } from '@/shared/native/notifications'
import { notices } from '@/shared/ui/notices'

import type { PopUp } from '../api'
import type { Arrivals } from '../live'
import type { Todo } from '../todo'

let arrive!: (news: Arrivals) => Promise<void>
const markRead = vi.fn()
vi.mock('../live', () => ({ useLiveNotifications: () => ({ start: vi.fn(), stop: vi.fn(), hear: vi.fn(), announcements: [], markRead, onArrival: (listener: typeof arrive) => ((arrive = listener), () => undefined) }) }))
const todos = ref<Todo[]>([])
vi.mock('../todo', () => ({ TODO_AREAS: [], useTodo: () => ({ items: todos, count: ref(0), refetch: vi.fn() }) }))
const run = vi.fn()
const follow = vi.fn()
const look = vi.fn()
vi.mock('../useTodoActions', () => ({ isQuiet: (what: string) => what.endsWith('_switch'), useTodoActions: () => ({ run, look, follow }) }))
vi.mock('../device', () => ({ useDeviceNotifications: () => ({ check: async () => 'granted', permission: 'granted' }) }))
vi.mock('../once', () => ({ mine: async () => true }))
vi.mock('../pictures', () => ({ usePictures: () => async () => undefined }))
vi.mock('@/features/transfer/transferFlow', () => ({ useTransferFlow: () => ({ moving: null }) }))
vi.mock('@/features/accounts/vendors', () => ({ useVendors: () => ({ providerById: ref(new Map([['codex', { vendor_id: 'openai' }]])), vendorIcon: () => 'openai', vendorLabel: () => 'OpenAI' }) }))
vi.mock('@/shared/live', () => ({ onLive: vi.fn(), onLiveAgain: vi.fn(), useLiveQueries: vi.fn() }))
vi.mock('vue-router', () => ({ useRouter: () => ({ push: vi.fn() }) }))
const front = vi.fn(() => false)
vi.mock('@/shared/native/presence', () => ({ inFront: () => front() }))
let lock!: (locked: boolean) => void
vi.mock('@/shared/native/desktop', () => ({ appLock: { read: async () => ({ locked: false }) }, onLock: (change: typeof lock) => ((lock = change), () => undefined) }))
const show = vi.fn<(notice: SystemNotice) => Promise<boolean>>(async () => true)
const close = vi.fn()
let click!: (click: NoticeClick) => void
vi.mock('@/shared/native/notifications', () => ({ systemNotifications: { show: (n: SystemNotice) => show(n), close: (ids: string[]) => close(ids), setBadge: vi.fn(), onClick: (handler: typeof click) => ((click = handler), () => undefined) } }))

const { default: NotificationRelay } = await import('./NotificationRelay.vue')

const question = (id = 'n1'): PopUp => ({
  id, category: 'waiting', level: 'warning', banner: true, sound: true, read: false, created_at: new Date().toISOString(),
  title: '「公司」要不要换成「个人」', title_reason: null, detail: '', detail_reason: null, link: '/w/ws/pools?id=p', ref_id: 'p', matter: 'switch:p',
  card: { kind: 'account', name: '公司', provider: 'codex', left: 12, line: { code: 'line_left', text: '还剩 12%', params: { left: 12 } }, actions: [{ do: 'accept_switch', name: '个人' }, { do: 'decline_switch', name: '' }] },
})
const news = (...popUp: PopUp[]): Arrivals => ({ popUp, announcements: [], settled: [] })
const named = /公司|个人|OpenAI/

describe('what the system is given', () => {
  beforeEach(() => {
    setActivePinia(createPinia())
    vi.clearAllMocks()
    todos.value = [{ id: 'switch:p', action: 'accept_switch' } as Todo]
    notices.value = []
    mount(NotificationRelay, { props: { workspaceId: 'ws' }, global: { stubs: { AnnouncementSheet: true } } })
  })

  it('has everything the card has: whose, one line, the buttons, and what it is about', async () => {
    await arrive(news(question()))
    expect(show.mock.calls[0]![0]).toMatchObject({
      id: 'n1', title: '公司', subtitle: 'OpenAI', body: '还剩 12%', thread: 'p', matter: 'switch:p', sound: true, quiet: false,
      buttons: [{ id: 'accept_switch', label: '换成「个人」' }, { id: 'decline_switch', label: '先不换' }],
    })
  })

  it('does by a button what the same button in the bell does', async () => {
    await arrive(news(question()))
    click({ id: 'n1', link: '/w/ws/pools?id=p', button: 'accept_switch' })
    await flushPromises()
    expect(run).toHaveBeenCalledWith(todos.value[0], 'accept_switch')
    expect([markRead.mock.calls[0], close.mock.calls.at(-1)]).toEqual([[['n1']], [['n1']]])
  })

  it('answers no question by a press beside the buttons', async () => {
    await arrive(news(question()))
    click({ id: 'n1', link: '/w/ws/pools?id=p', button: null })
    await flushPromises()
    expect([look.mock.calls, run.mock.calls]).toEqual([[[todos.value[0]]], []])
    todos.value = [{ id: 'switch:p', action: 'approve' } as Todo] // what only leads somewhere goes there at once
    click({ id: 'n1', link: '/w/ws/work?id=w', matter: 'switch:p' })
    await flushPromises()
    expect(run).toHaveBeenCalledWith(todos.value[0], undefined)
  })

  it('knows one from before the app was started again by what the system has kept', async () => {
    click({ id: 'old', link: '/w/ws/pools?id=p', matter: 'switch:p', button: 'decline_switch' })
    await flushPromises()
    expect(run).toHaveBeenCalledWith(todos.value[0], 'decline_switch')
    todos.value = [] // answered at another computer meanwhile
    click({ id: 'old', link: '/w/ws/pools?id=p', matter: 'switch:p', button: 'accept_switch' })
    await flushPromises()
    expect(run).toHaveBeenCalledTimes(1)
    expect(follow).toHaveBeenCalledWith(expect.objectContaining({ link: '/w/ws/pools?id=p' }), 'accept_switch')
  })

  it('has no name and no button while the app is locked, and what was there loses them', async () => {
    await arrive(news(question()))
    lock(true)
    await flushPromises()
    const replaced = show.mock.calls.at(-1)![0]
    expect(replaced).toMatchObject({ id: 'n1', title: '等你批准', body: '解锁 ThingPrism 后查看', quiet: true, sound: false })
    front.mockReturnValue(true) // the window may lie open, with the cover on it
    await arrive(news(question('n2')))
    const fresh = show.mock.calls.at(-1)![0]
    expect(fresh).toMatchObject({ id: 'n2', title: '等你批准', quiet: false, sound: true })
    for (const notice of [replaced, fresh]) {
      expect(JSON.stringify([notice.title, notice.subtitle, notice.body, notice.thread])).not.toMatch(named)
      expect([notice.buttons, notice.picture]).toEqual([undefined, undefined])
    }
    expect(notices.value).toEqual([])
    lock(false)
    expect(close).toHaveBeenLastCalledWith(['n1', 'n2'])
  })

  it('is a card on the page while somebody looks at it', async () => {
    front.mockReturnValue(true)
    await arrive(news(question()))
    expect(show).not.toHaveBeenCalled()
    expect(notices.value[0]).toMatchObject({ title: '公司', whose: 'OpenAI', left: 12 })
    notices.value[0]!.actions![1]!.run!()
    await flushPromises()
    expect(run).toHaveBeenCalledWith(todos.value[0], 'decline_switch')
  })
})
