import { createPinia, setActivePinia } from 'pinia'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import type { Announcement, NotificationItem, Pulse } from './api'

const fetchPulse = vi.fn<(workspaceId: string, after: string | null) => Promise<Pulse>>()
const markNotificationsRead = vi.fn(async () => ({ unread: 0 }))
const markAnnouncementRead = vi.fn(async () => undefined)
vi.mock('./api', () => ({
  fetchPulse: (ws: string, after: string | null) => fetchPulse(ws, after),
  markNotificationsRead: () => markNotificationsRead(),
  markAnnouncementRead: () => markAnnouncementRead(),
}))

const { useLiveNotifications, POLL_VISIBLE_MS } = await import('./live')

function note(id: string, title = id): NotificationItem {
  return {
    id,
    category: 'proxy_problem',
    level: 'error',
    title,
    title_reason: null,
    detail: '',
    detail_reason: null,
    link: '',
    read: false,
    created_at: '2026-12-12T00:00:00Z',
  }
}

function notice(id: string, extra: Partial<Announcement> = {}): Announcement {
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
    ...extra,
  }
}

function pulse(extra: Partial<Pulse> = {}): Pulse {
  return { unread: 0, latest: [], cursor: null, announcements: [], ...extra }
}

describe('live notifications', () => {
  beforeEach(() => {
    setActivePinia(createPinia())
    vi.useFakeTimers()
    fetchPulse.mockReset()
  })
  afterEach(() => {
    useLiveNotifications().stop()
    vi.useRealTimers()
  })

  it('pops up only what arrives after the app opened', async () => {
    const live = useLiveNotifications()
    const heard: string[] = []
    live.onArrival(({ notifications, announcements }) => heard.push(...notifications.map((n) => n.id), ...announcements.map((a) => a.id)))
    fetchPulse.mockResolvedValueOnce(pulse({ unread: 2, cursor: 'n2', announcements: [notice('old')] }))

    live.start('w1')
    await vi.waitFor(() => expect(live.ready).toBe(true))

    expect(fetchPulse).toHaveBeenLastCalledWith('w1', null)
    expect(heard).toEqual([])
    expect(live.total).toBe(3)

    fetchPulse.mockResolvedValueOnce(
      pulse({ unread: 3, cursor: 'n3', latest: [note('n3')], announcements: [notice('new'), notice('old')] }),
    )
    await vi.advanceTimersByTimeAsync(POLL_VISIBLE_MS)

    expect(fetchPulse).toHaveBeenLastCalledWith('w1', 'n2')
    expect(heard).toEqual(['n3', 'new'])
    expect(live.unread).toBe(3)
  })

  it('asks for everything once it has looked and found nothing', async () => {
    const live = useLiveNotifications()
    fetchPulse.mockResolvedValue(pulse())
    live.start('w1')
    await vi.waitFor(() => expect(live.ready).toBe(true))

    await vi.advanceTimersByTimeAsync(POLL_VISIBLE_MS)

    expect(fetchPulse).toHaveBeenLastCalledWith('w1', '00000000-0000-0000-0000-000000000000')
  })

  it('marks announcements read at once and starts over in another workspace', async () => {
    const live = useLiveNotifications()
    fetchPulse.mockResolvedValue(pulse({ announcements: [notice('a1')] }))
    live.start('w1')
    await vi.waitFor(() => expect(live.ready).toBe(true))

    await live.readAnnouncement('a1')
    expect(live.unreadAnnouncements).toBe(0)
    expect(markAnnouncementRead).toHaveBeenCalledOnce()

    live.start('w2')
    expect(live.announcements).toEqual([])
    await vi.waitFor(() => expect(fetchPulse).toHaveBeenLastCalledWith('w2', null))
  })
})
