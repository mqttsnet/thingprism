import { defineStore } from 'pinia'
import { computed, ref } from 'vue'

import { fetchPulse, markAnnouncementRead, markNotificationsRead, type Announcement, type NotificationItem } from './api'

/** The live channel says when there is news; this is the net below it, for an event that was missed. */
export const POLL_MS = 60_000
/** `after` once the app has looked, when there was nothing yet: every notification is newer. */
const BEFORE_EVERYTHING = '00000000-0000-0000-0000-000000000000'

export interface Arrivals {
  notifications: NotificationItem[]
  announcements: Announcement[]
}

type Listener = (arrivals: Arrivals) => void

/**
 * The live state behind the bell, the banners and the pop-ups: unread count, announcements in
 * effect, and what arrived since the app opened. It asks `…/notifications/pulse` whenever the live
 * channel says that something changed (./components/NotificationRelay.vue).
 *
 * Nothing that was there when the app opened pops up: the first answer only sets the cursor.
 */
export const useLiveNotifications = defineStore('live-notifications', () => {
  const workspaceId = ref<string | null>(null)
  const unread = ref(0)
  const announcements = ref<Announcement[]>([])
  const cursor = ref<string | null>(null)
  const ready = ref(false)
  /** Goes up whenever the inbox changed, so lists that show it fetch again. */
  const version = ref(0)

  const unreadAnnouncements = computed(() => announcements.value.filter((a) => !a.read).length)
  const total = computed(() => unread.value + unreadAnnouncements.value)

  const listeners = new Set<Listener>()
  let known = new Set<string>()
  let timer: ReturnType<typeof setTimeout> | undefined
  let busy = false
  let again = false

  function visible() {
    return globalThis.document?.visibilityState !== 'hidden'
  }

  function schedule() {
    clearTimeout(timer)
    if (workspaceId.value) timer = setTimeout(() => void refresh(), POLL_MS)
  }

  async function refresh(): Promise<void> {
    const ws = workspaceId.value
    if (!ws) return
    if (busy) {
      again = true // the answer on its way may be older than the news
      return
    }
    busy = true
    try {
      const pulse = await fetchPulse(ws, ready.value ? (cursor.value ?? BEFORE_EVERYTHING) : null)
      if (ws !== workspaceId.value) return
      const fresh = ready.value ? pulse.announcements.filter((a) => !a.read && !known.has(a.id)) : []
      known = new Set(pulse.announcements.map((a) => a.id))
      if (pulse.unread !== unread.value || pulse.cursor !== cursor.value) version.value += 1
      unread.value = pulse.unread
      cursor.value = pulse.cursor
      announcements.value = pulse.announcements
      const first = !ready.value
      ready.value = true
      if (!first && (pulse.latest.length || fresh.length)) {
        for (const listener of listeners) listener({ notifications: pulse.latest, announcements: fresh })
      }
    } catch {
      // Offline, restarting or signed out: the next round tries again.
    } finally {
      busy = false
      schedule()
      if (again) {
        again = false
        void refresh()
      }
    }
  }

  function onVisible() {
    if (visible()) void refresh()
  }

  function start(id: string) {
    if (workspaceId.value === id) return
    stop()
    workspaceId.value = id
    globalThis.document?.addEventListener('visibilitychange', onVisible)
    globalThis.addEventListener?.('focus', onVisible)
    void refresh()
  }

  function stop() {
    clearTimeout(timer)
    globalThis.document?.removeEventListener('visibilitychange', onVisible)
    globalThis.removeEventListener?.('focus', onVisible)
    workspaceId.value = null
    unread.value = 0
    announcements.value = []
    cursor.value = null
    ready.value = false
    known = new Set()
  }

  /** Be told about notifications and announcements that arrive while the app is open. */
  function onArrival(listener: Listener): () => void {
    listeners.add(listener)
    return () => listeners.delete(listener)
  }

  async function markRead(ids: string[] | 'all'): Promise<void> {
    const ws = workspaceId.value
    if (!ws || (ids !== 'all' && !ids.length)) return
    const result = await markNotificationsRead(ws, ids === 'all' ? { all: true } : { ids, all: false })
    unread.value = result.unread
    version.value += 1
  }

  async function readAnnouncement(id: string): Promise<void> {
    const ws = workspaceId.value
    const target = announcements.value.find((a) => a.id === id)
    if (!ws || !target || target.read) return
    announcements.value = announcements.value.map((a) => (a.id === id ? { ...a, read: true } : a))
    await markAnnouncementRead(ws, id)
  }

  return {
    workspaceId,
    unread,
    announcements,
    cursor,
    ready,
    version,
    unreadAnnouncements,
    total,
    start,
    stop,
    refresh,
    onArrival,
    markRead,
    readAnnouncement,
  }
})
