<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, watch } from 'vue'
import { useRouter } from 'vue-router'

import { useTransferFlow } from '@/features/transfer/transferFlow'
import { t } from '@/shared/i18n/text'
import { onLive, onLiveAgain, useLiveQueries } from '@/shared/live'
import { chime } from '@/shared/native/chime'
import { systemNotifications, type NoticeClick } from '@/shared/native/notifications'
import { currentShell } from '@/shared/native/platform'
import { inFront } from '@/shared/native/presence'
import { closeNotice, noticesHeld, showNotice, type NoticeFace } from '@/shared/ui/notices'

import type { NotificationLevel } from '../api'
import { useDeviceNotifications } from '../device'
import { actionText, useFaces, type CardAction, type CardDo } from '../faces'
import { CARD } from '../levels'
import { useLiveNotifications, type Arrivals } from '../live'
import { mine } from '../once'
import { TODO_AREAS, useTodo } from '../todo'
import { useTodoActions, type Lead } from '../useTodoActions'
import AnnouncementSheet from './AnnouncementSheet.vue'

/**
 * Lives as long as the frame: shows what the server gives this page to show (a card while it is in
 * front, a system notification while it is not), takes it back once it is settled, puts the number of
 * open matters on the Dock or taskbar icon, and opens announcements that ask for a dialog.
 */
const props = defineProps<{ workspaceId: string }>()
const live = useLiveNotifications()
const device = useDeviceNotifications()
const router = useRouter()
const todo = useTodo(() => props.workspaceId)
const { run, follow: lead } = useTodoActions()
const faces = useFaces()

/** More than this at once become one: twenty banners are read by nobody. */
const SHOWN_AT_ONCE = 3
const MORE = 'more'
const SECONDS: Record<NotificationLevel, number> = { info: 7, success: 7, warning: 10, error: 15 }
/** What cannot be done at once can be left for later; the bell keeps it. */
const CAN_WAIT: ReadonlySet<CardDo> = new Set(['change_proxy', 'check_exit'])
const ASKED_KEY = 'thingprism.notifications.asked'

watch(() => props.workspaceId, (id) => live.start(id), { immediate: true })
onBeforeUnmount(() => live.stop())
onLive('list.changed', (event) => {
  if (event.what === 'notifications') live.hear()
})
onLiveAgain(() => live.hear())

// The number on the app's icon is the bell's: what still has to be done, not how much there is to read.
watch(todo.count, (count) => void systemNotifications.setBadge(count), { immediate: true })
onBeforeUnmount(() => void systemNotifications.setBadge(0))
useLiveQueries({ what: TODO_AREAS, keys: () => [['todo', props.workspaceId]] })
// The dialog about a moved sign-in was closed: it may have been answered.
const transfer = useTransferFlow()
watch(() => transfer.moving, (id) => id === null && void todo.refetch())

const openInbox = (query?: Record<string, string>) =>
  void router.push({ name: 'notifications', params: { workspaceId: props.workspaceId }, query })

interface Item extends Lead {
  id: string
  face: NoticeFace
  level: NotificationLevel
  banner: boolean
  sound: boolean
  actions: readonly CardAction[]
  matter: string | null
}

function items({ popUp, announcements }: Arrivals): Item[] {
  const now = new Date()
  return [
    ...popUp.map((item) => ({
      id: item.id,
      face: faces.ofNotification(item, { now }),
      level: item.level,
      banner: item.banner,
      sound: item.sound,
      link: item.link,
      about: item.ref_id,
      actions: item.card?.actions ?? [],
      matter: item.matter,
    })),
    // Everybody gets an announcement on every page; one that asks for a dialog opens it by itself.
    ...announcements
      .filter((a) => a.display !== 'popup')
      .map((a) => ({ id: a.id, face: faces.ofAnnouncement(a), level: a.level, banner: true, sound: false, link: '', actions: [], matter: null })),
  ]
}

/** The to-do behind it, as long as it is open. It may have come in after the list was fetched. */
async function taskOf(matter: string | null) {
  const found = () => todo.items.value.find((item) => item.id === matter)
  if (matter && !found()) await todo.refetch()
  return found()
}

/** Without `what` it was a press on the notification itself, which leads to the thing. */
async function press(item: Pick<Item, 'id' | 'matter'> & Lead, what?: CardDo) {
  if (item.id === MORE) return openInbox()
  if (live.announcements.some((a) => a.id === item.id)) return openInbox({ tab: 'announcements' })
  void live.markRead([item.id])
  const task = await taskOf(item.matter)
  if (task) await run(task, what)
  else if (what || item.link) await lead(item, what)
  else openInbox()
}

/** What was shown lately, for a click on the system's notification of it. */
const shown = new Map<string, Item>()

const cardId = (id: string) => `${CARD}${id}`

function showCard(item: Item) {
  const later = item.actions.some((action) => CAN_WAIT.has(action.do)) ? [{ label: t('notifications.relay.later') }] : []
  showNotice({
    ...item.face,
    id: cardId(item.id),
    seconds: SECONDS[item.level],
    open: () => void press(item),
    actions: [...item.actions.map((action, at) => ({ label: actionText(action), main: at === 0, run: () => void press(item, action.do) })), ...later],
  })
}

async function allowed(): Promise<boolean> {
  if ((await device.check()) === 'default' && currentShell() === 'desktop') await device.request()
  return device.permission === 'granted'
}

const stopListening = live.onArrival(async (news) => {
  for (const id of news.settled) closeNotice(cardId(id))
  systemNotifications.close(news.settled)

  const due: Item[] = []
  for (const item of items(news)) if (await mine(item.id)) due.push(item)
  for (const item of due) shown.set(item.id, item)
  if (!due.length) return
  const banners = due.filter((item) => item.banner)
  const loud = due.some((item) => item.sound)
  if (inFront()) {
    if (!noticesHeld.value) banners.slice(0, SHOWN_AT_ONCE).forEach(showCard)
    if (loud) chime()
    void offer()
    return
  }
  if (!banners.length || !(await allowed())) {
    if (loud) chime()
    return
  }
  for (const { id, face, sound, link } of banners.slice(0, SHOWN_AT_ONCE))
    await systemNotifications.show({ id, title: face.title, body: face.text ?? '', sound, link })
  const more = banners.length - SHOWN_AT_ONCE
  if (more > 0) await systemNotifications.show({ id: MORE, title: 'ThingPrism', body: t('notifications.relay.more', { count: more }) })
})
onBeforeUnmount(stopListening)

/** A browser lets a page ask only after a click: offer it once, when there is something to be told. */
async function offer() {
  if (currentShell() !== 'browser' || device.support !== 'supported' || (await device.check()) !== 'default') return
  try {
    if (globalThis.localStorage?.getItem(ASKED_KEY)) return
    globalThis.localStorage?.setItem(ASKED_KEY, '1')
  } catch {
    return // it would ask every time
  }
  showNotice({
    id: 'notifications-allow',
    icon: 'bell',
    tint: 'info',
    title: t('notifications.relay.offer'),
    text: t('notifications.relay.offerText'),
    actions: [{ label: t('notifications.device.allow'), main: true, run: () => void device.request() }, { label: t('notifications.relay.notNow') }],
  })
}

const clicked = ({ id, link }: NoticeClick) => void press(shown.get(id) ?? { id, link, matter: null })
let stopClicks: (() => void) | undefined
onMounted(() => {
  stopClicks = systemNotifications.onClick(clicked)
  void device.check()
})
onBeforeUnmount(() => stopClicks?.())

const popup = computed(() => live.announcements.find((a) => a.display === 'popup' && !a.read))
</script>

<template>
  <AnnouncementSheet :announcement="popup" :workspace-id="workspaceId" @acknowledge="popup && live.readAnnouncement(popup.id)" />
</template>
