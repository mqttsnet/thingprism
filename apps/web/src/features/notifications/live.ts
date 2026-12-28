import { defineStore } from 'pinia'
import { computed, ref } from 'vue'

import { systemNotifications } from '@/shared/native/notifications'
import { currentShell } from '@/shared/native/platform'
import { idleSeconds, inFront, placeId } from '@/shared/native/presence'

import { fetchPulse, markAnnouncementRead, markNotificationsRead, type Announcement, type Place, type PopUp } from './api'

/** The live channel says when there is news; this is the net below it, and how the server knows that
 * somebody is here. */
export const POLL_MS = 60_000
/** Of the tabs of one browser the one in front asks first, so that what pops up pops up there. */
export const AFTER_THE_FRONT_MS = 500
/** `after` once the app has looked, when there was nothing yet: every notification is newer. */
const BEFORE_EVERYTHING = '00000000-0000-0000-0000-000000000000'

export interface Arrivals {
  /** What the server gives this page to show; it gives it to no other. */
  popUp: PopUp[]
  announcements: Announcement[]
  /** What was shown lately and needs nobody any more. */
  settled: string[]
}

type Listener = (arrivals: Arrivals) => void

/** Where this page is and whether anybody is there. */
async function place(): Promise<Place> {
  const shell = currentShell()
  const allowed = await systemNotifications.permission()
  return {
    id: placeId(),
    kind: shell === 'mobile' ? 'phone' : shell,
    idle_seconds: await idleSeconds(),
    in_front: inFront(),
    // A desktop app that never asked does so when something is due.
    can_show: allowed === 'granted' || (shell === 'desktop' && allowed === 'default'),
  }
}

/**
 * The live state behind the bell, the banners and the pop-ups: unread count, announcements in
 * effect, and what is to pop up here. It asks `…/notifications/pulse` whenever the live channel says
 * that something changed (./components/NotificationRelay.vue).
 *
 * Nothing that was there when the app opened pops up: the first answer only says from where on.
 */
export const useLiveNotifications = defineStore('live-notifications', () => {
  const workspaceId = ref<string | null>(null)
  const unread = ref(0)
  const announcements = ref<Announcement[]>([])
  const ready = ref(false)
  /** Goes up whenever the inbox changed, so lists that show it fetch again. */
  const version = ref(0)

  const unreadAnnouncements = computed(() => announcements.value.filter((a) => !a.read).length)
  const total = computed(() => unread.value + unreadAnnouncements.value)

  const listeners = new Set<Listener>()
  let known = new Set<string>()
  /** The newest notification when the app opened. */
  let opened: string | null = null
  let newest: string | null = null
  let timer: ReturnType<typeof setTimeout> | undefined
  let soon: ReturnType<typeof setTimeout> | undefined
  let busy = false
  let again = false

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
      const pulse = await fetchPulse(ws, { after: ready.value ? (opened ?? BEFORE_EVERYTHING) : null, place: await place() })
      if (ws !== workspaceId.value) return
      const fresh = ready.value ? pulse.announcements.filter((a) => !a.read && !known.has(a.id)) : []
      known = new Set(pulse.announcements.map((a) => a.id))
      if (pulse.unread !== unread.value || pulse.cursor !== newest) version.value += 1
      unread.value = pulse.unread
      newest = pulse.cursor
      announcements.value = pulse.announcements
      if (!ready.value) opened = pulse.cursor
      ready.value = true
      if (pulse.pop_up.length || fresh.length || pulse.settled.length) {
        for (const listener of listeners) listener({ popUp: pulse.pop_up, announcements: fresh, settled: pulse.settled })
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

  /** The live channel has said that something changed. Every tab hears it. */
  function hear() {
    clearTimeout(soon)
    if (inFront()) void refresh()
    else soon = setTimeout(() => void refresh(), AFTER_THE_FRONT_MS)
  }

  /** Somebody is back: say so at once, or the next notification would go to another computer. */
  function onReturn() {
    if (globalThis.document?.visibilityState !== 'hidden') void refresh()
  }

  function start(id: string) {
    if (workspaceId.value === id) return
    stop()
    workspaceId.value = id
    globalThis.document?.addEventListener('visibilitychange', onReturn)
    globalThis.addEventListener?.('focus', onReturn)
    void refresh()
  }

  function stop() {
    clearTimeout(timer)
    clearTimeout(soon)
    globalThis.document?.removeEventListener('visibilitychange', onReturn)
    globalThis.removeEventListener?.('focus', onReturn)
    workspaceId.value = null
    unread.value = 0
    announcements.value = []
    opened = newest = null
    ready.value = false
    known = new Set()
  }

  /** Be told what is to pop up while the app is open, and what of it can go. */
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

  return { workspaceId, unread, announcements, ready, version, unreadAnnouncements, total, start, stop, refresh, hear, onArrival, markRead, readAnnouncement }
})
