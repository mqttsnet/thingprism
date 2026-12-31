import { computed, shallowRef, type Ref } from 'vue'
import { useRouter } from 'vue-router'

import { attempt } from '@/shared/api/attempt'
import { t } from '@/shared/i18n/text'
import { useNow } from '@/shared/lib/useNow'
import { toastUndo } from '@/shared/ui/toast'

import { clearNotifications, deleteNotification, type NotificationItem } from './api'
import type { Entry } from './entries'
import { useFaces, type CardDo } from './faces'
import { useLiveNotifications } from './live'
import { useTodo } from './todo'
import { useTodoActions } from './useTodoActions'

/** Put away here and not yet said to the server, or still in a list that was fetched before. */
const hidden = shallowRef<ReadonlySet<string>>(new Set())
const hide = (ids: readonly string[]) => (hidden.value = new Set([...hidden.value, ...ids]))
const unhide = (ids: readonly string[]) => (hidden.value = new Set([...hidden.value].filter((id) => !ids.includes(id))))

/**
 * What the bell and the page 通知 have in common: the cards of what waits and of what has happened, and what
 * a press, a button and a swipe do. `items` are the notifications that were fetched, newest first.
 */
export function useNotices(workspaceId: Readonly<Ref<string>>, items: Readonly<Ref<readonly NotificationItem[]>>) {
  const router = useRouter()
  const live = useLiveNotifications()
  const todo = useTodo(workspaceId)
  const { run, follow } = useTodoActions()
  const faces = useFaces()
  const now = useNow()

  const todos = computed<Entry[]>(() =>
    todo.items.value.map((item) => ({
      key: item.id,
      kind: 'waiting',
      face: faces.ofTodo(item, { now: now.value }),
      // Where the matter itself has no beginning: when it was told.
      at: item.since ?? items.value.find((told) => told.matter === item.id)?.created_at ?? null,
      actions: item.card.actions ?? [],
      todo: item,
    })),
  )

  /** What still waits stands above with its button; the news does not say it a second time. */
  const news = computed<Entry[]>(() => {
    const waiting = new Set(todo.items.value.map((item) => item.id))
    return [
      ...live.announcements
        .filter((item) => !item.read)
        .map((item): Entry => ({ key: item.id, kind: 'announcement', face: faces.ofAnnouncement(item), at: item.starts_at, actions: [], announcement: item })),
      ...items.value
        .filter((item) => !hidden.value.has(item.id) && (!item.matter || !waiting.has(item.matter)))
        .map((item): Entry => ({ key: item.id, kind: item.category, face: faces.ofNotification(item, { now: now.value }), at: item.created_at, actions: [], item })),
    ]
  })

  const openAnnouncements = () => void router.push({ name: 'notifications', params: { workspaceId: workspaceId.value }, query: { tab: 'announcements' } })

  function open(entry: Entry) {
    if (entry.announcement) return openAnnouncements()
    if (entry.item?.link) void follow({ link: entry.item.link, about: entry.item.ref_id })
  }

  function act(entry: Entry, what: CardDo) {
    if (entry.todo) void run(entry.todo, what)
  }

  async function putAway(entry: Entry) {
    if (entry.announcement) return void live.readAnnouncement(entry.announcement.id)
    hide([entry.key])
    if (await attempt(deleteNotification(workspaceId.value, entry.key), t('notifications.clearFailed'))) await live.refresh()
    else unhide([entry.key])
  }

  /** All that has happened; what still has to be done stays. It can be taken back while the line is there. */
  function clearAll() {
    const shown = news.value.flatMap((entry) => (entry.item ? [entry.item.id] : []))
    const read = news.value.flatMap((entry) => (entry.announcement ? [entry.announcement.id] : []))
    const newest = shown.reduce((a, b) => (a > b ? a : b), '')
    const ws = workspaceId.value
    hide(shown)
    const finish = () => {
      for (const id of read) void live.readAnnouncement(id)
    }
    if (!newest) return finish()
    toastUndo(t('notifications.cleared'), {
      commit: async () => {
        finish()
        if (await attempt(clearNotifications(ws, newest), t('notifications.clearFailed'))) await live.refresh()
        else unhide(shown)
      },
      undo: () => unhide(shown),
    })
  }

  return { todo, todos, news, now, open, act, putAway, clearAll }
}
