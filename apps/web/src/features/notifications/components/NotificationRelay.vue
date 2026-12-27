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
import { closeNotice, noticesHeld, showNotice } from '@/shared/ui/notices'

import { openLink, type NotificationLevel, type PopUp } from '../api'
import { useDeviceNotifications } from '../device'
import { CARD, CATEGORY_ICONS } from '../levels'
import { useLiveNotifications, type Arrivals } from '../live'
import { mine } from '../once'
import { detailOf, titleOf } from '../texts'
import { TODO_AREAS, useTodo } from '../todo'
import { useTodoActions } from '../useTodoActions'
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
const { run } = useTodoActions()

/** More than this at once become one: twenty banners are read by nobody. */
const SHOWN_AT_ONCE = 3
const MORE = 'more'
const SECONDS: Record<NotificationLevel, number> = { info: 8, success: 8, warning: 10, error: 15 }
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

interface Item {
  id: string
  title: string
  body: string
  icon: string
  level: NotificationLevel
  banner: boolean
  sound: boolean
  link: string
}

const SHORT = 120
const shorten = (text: string) => (text.length > SHORT ? `${text.slice(0, SHORT)}…` : text)

function fromPopUp(item: PopUp): Item {
  const { id, level, banner, sound, link, category } = item
  return { id, level, banner, sound, link, title: titleOf(item), body: detailOf(item), icon: CATEGORY_ICONS[category] }
}

function items({ popUp, announcements }: Arrivals): Item[] {
  return [
    ...popUp.map(fromPopUp),
    // Everybody gets an announcement on every page; one that asks for a dialog opens it by itself.
    ...announcements
      .filter((a) => a.display !== 'popup')
      .map((a) => ({
        id: a.id,
        title: t('notifications.relay.newAnnouncement', { title: a.title }),
        body: shorten(a.body),
        icon: CATEGORY_ICONS.announcement,
        level: a.level,
        banner: true,
        sound: false,
        link: '',
      })),
  ]
}

/** What waits for the user is done right away; anything else is opened. */
function follow({ id, link }: NoticeClick) {
  if (id === MORE) return openInbox()
  if (live.announcements.some((a) => a.id === id)) return openInbox({ tab: 'announcements' })
  void live.markRead([id])
  const matter = matters.get(id)
  const task = matter && todo.items.value.find((item) => item.id === matter)
  if (task) void run(task)
  else if (link) openLink(router, link, props.workspaceId)
  else openInbox()
}
/** Which to-do a notification that was shown is about. */
const matters = new Map<string, string>()

const cardId = (id: string) => `${CARD}${id}`

function showCard({ id, title, body, icon, level, link }: Item) {
  showNotice({
    id: cardId(id),
    title,
    text: body || undefined,
    icon,
    seconds: SECONDS[level],
    actions: [{ label: t('notifications.relay.view'), main: true, run: () => follow({ id, link }) }, { label: t('notifications.relay.later') }],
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
  for (const { id, matter } of news.popUp) if (matter) matters.set(id, matter)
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
  const shown = banners.slice(0, SHOWN_AT_ONCE)
  for (const { id, title, body, sound, link } of shown) await systemNotifications.show({ id, title, body, sound, link })
  const more = banners.length - shown.length
  if (more) await systemNotifications.show({ id: MORE, title: 'ThingPrism', body: t('notifications.relay.more', { count: more }) })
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
    title: t('notifications.relay.offer'),
    text: t('notifications.relay.offerText'),
    actions: [{ label: t('notifications.device.allow'), main: true, run: () => void device.request() }, { label: t('notifications.relay.notNow') }],
  })
}

let stopClicks: (() => void) | undefined
onMounted(() => {
  stopClicks = systemNotifications.onClick(follow)
  void device.check()
})
onBeforeUnmount(() => stopClicks?.())

const popup = computed(() => live.announcements.find((a) => a.display === 'popup' && !a.read))
</script>

<template>
  <AnnouncementSheet :announcement="popup" :workspace-id="workspaceId" @acknowledge="popup && live.readAnnouncement(popup.id)" />
</template>
