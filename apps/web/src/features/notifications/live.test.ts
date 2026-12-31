import { createPinia, setActivePinia } from 'pinia'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import type { Announcement, PopUp, Pulse } from './api'

type Asked = { after: string | null; place: { id: string; idle_seconds: number; in_front: boolean; can_show: boolean } }
const fetchPulse = vi.fn<(workspaceId: string, body: Asked) => Promise<Pulse>>()
const markAnnouncementRead = vi.fn(async () => undefined)
vi.mock('./api', () => ({
  fetchPulse: (ws: string, body: Asked) => fetchPulse(ws, body),
  markNotificationsRead: async () => ({ unread: 0 }),
  markAnnouncementRead: () => markAnnouncementRead(),
}))

const { useLiveNotifications, AFTER_THE_FRONT_MS, POLL_MS } = await import('./live')

function note(id: string): PopUp {
  return {
    id,
    category: 'proxy_problem',
    level: 'error',
    card: null,
    title: id,
    title_reason: null,
    detail: '',
    detail_reason: null,
    link: '',
    ref_id: null,
    matter: null,
    read: false,
    created_at: '2026-12-12T00:00:00Z',
    banner: true,
    sound: true,
  }
}

function notice(id: string): Announcement {
  return {
    id,
    scope: 'workspace',
    title: id,
    body: '',
    level: 'info',
    display: 'banner',
    link: '',
    link_label: '',
    pinned: false,
    starts_at: '2026-12-12T00:00:00Z',
    ends_at: null,
    author_name: 'Owner',
    read: false,
  }
}

const pulse = (extra: Partial<Pulse> = {}): Pulse => ({ unread: 0, pop_up: [], settled: [], cursor: null, announcements: [], ...extra })
const asked = () => fetchPulse.mock.lastCall?.[1]

describe('live notifications', () => {
  beforeEach(() => {
    setActivePinia(createPinia())
    vi.useFakeTimers()
    vi.spyOn(document, 'hasFocus').mockReturnValue(true)
    fetchPulse.mockReset()
    fetchPulse.mockResolvedValue(pulse())
  })
  afterEach(() => {
    useLiveNotifications().stop()
    vi.useRealTimers()
    vi.restoreAllMocks()
  })

  async function opened(id = 'w1') {
    const live = useLiveNotifications()
    live.start(id)
    await vi.waitFor(() => expect(live.ready).toBe(true))
    return live
  }

  it('shows what the server gives it, and nothing that was there when the app opened', async () => {
    const heard: string[] = []
    useLiveNotifications().onArrival(({ popUp, announcements, settled }) =>
      heard.push(...popUp.map((n) => n.id), ...announcements.map((a) => a.id), ...settled.map((id) => `-${id}`)),
    )
    fetchPulse.mockResolvedValueOnce(pulse({ unread: 2, cursor: 'n2', announcements: [notice('old')] }))
    const live = await opened()
    expect(asked()?.after).toBeNull()
    expect(heard).toEqual([])
    expect(live.total).toBe(3)

    fetchPulse.mockResolvedValueOnce(
      pulse({ unread: 3, cursor: 'n3', pop_up: [note('n3')], settled: ['n1'], announcements: [notice('new'), notice('old')] }),
    )
    live.hear()
    await vi.waitFor(() => expect(heard).toEqual(['n3', 'new', '-n1']))
    expect(live.unread).toBe(3)

    // Always from where the app opened: one that was committed late is not missed.
    await vi.advanceTimersByTimeAsync(POLL_MS)
    expect(asked()?.after).toBe('n2')
  })

  it('asks for everything once it has looked and found nothing', async () => {
    await opened()
    await vi.advanceTimersByTimeAsync(POLL_MS)
    expect(asked()?.after).toBe('00000000-0000-0000-0000-000000000000')
  })

  it('lets the tab in front ask first', async () => {
    const live = await opened()
    const before = fetchPulse.mock.calls.length
    vi.mocked(document.hasFocus).mockReturnValue(false)
    live.hear()
    live.hear()
    await vi.advanceTimersByTimeAsync(AFTER_THE_FRONT_MS - 50)
    expect(fetchPulse).toHaveBeenCalledTimes(before)
    await vi.advanceTimersByTimeAsync(100)
    expect(fetchPulse).toHaveBeenCalledTimes(before + 1)
    expect(asked()?.place.in_front).toBe(false)
  })

  it('says how long nobody has been there', async () => {
    await opened()
    dispatchEvent(new Event('pointermove'))
    await vi.advanceTimersByTimeAsync(POLL_MS)
    expect(asked()?.place).toMatchObject({ idle_seconds: 60, in_front: true, can_show: false })
    expect(asked()?.place.id).toMatch(/^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/)
    const { id } = asked()!.place
    await vi.advanceTimersByTimeAsync(POLL_MS)
    expect(asked()?.place.id).toBe(id)
  })

  it('asks again when there is news while an answer is on its way', async () => {
    const live = await opened()
    let answer: (value: Pulse) => void = () => undefined
    fetchPulse.mockImplementationOnce(() => new Promise((resolve) => (answer = resolve)))
    live.hear()
    await vi.waitFor(() => expect(asked()).toBeDefined())
    await vi.advanceTimersByTimeAsync(1)
    const before = fetchPulse.mock.calls.length
    live.hear()
    answer(pulse())
    await vi.waitFor(() => expect(fetchPulse).toHaveBeenCalledTimes(before + 1))
  })

  it('marks announcements read at once and starts over in another workspace', async () => {
    fetchPulse.mockResolvedValue(pulse({ announcements: [notice('a1')] }))
    const live = await opened()

    await live.readAnnouncement('a1')
    expect(live.unreadAnnouncements).toBe(0)
    expect(markAnnouncementRead).toHaveBeenCalledOnce()

    live.start('w2')
    expect(live.announcements).toEqual([])
    await vi.waitFor(() => expect(fetchPulse).toHaveBeenLastCalledWith('w2', expect.objectContaining({ after: null })))
  })
})
