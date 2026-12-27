<script setup lang="ts">
import { computed, onBeforeUnmount, watch } from 'vue'
import { useRouter } from 'vue-router'

import { t } from '@/shared/i18n/text'
import { systemNotifications } from '@/shared/native/notifications'
import { onLive, onLiveAgain, useLiveQueries } from '@/shared/live'
import { showNotice } from '@/shared/ui/notices'

import { openLink, usePreferences, type Category, type NotificationLevel } from '../api'
import { useDeviceNotifications } from '../device'
import { CATEGORY_ICONS } from '../levels'
import { useLiveNotifications, type Arrivals } from '../live'
import { detailOf, titleOf } from '../texts'
import { TODO_AREAS, useTodo } from '../todo'
import AnnouncementSheet from './AnnouncementSheet.vue'

/**
 * Lives as long as the frame: keeps the live state polling, shows what arrives (a card when the
 * window is in front, a system notification when it is not), puts the unread count on the Dock or
 * taskbar icon, and opens announcements that ask for a dialog.
 */
const props = defineProps<{ workspaceId: string }>()
const live = useLiveNotifications()
const device = useDeviceNotifications()
const router = useRouter()
const prefs = usePreferences(() => props.workspaceId)

const SHOWN_AT_ONCE = 3
const SECONDS: Record<NotificationLevel, number> = { info: 8, success: 8, warning: 10, error: 15 }

watch(() => props.workspaceId, (id) => live.start(id), { immediate: true })
onLive('list.changed', (event) => {
  if (event.what === 'notifications') void live.refresh()
})
onLiveAgain(() => void live.refresh())
onBeforeUnmount(() => live.stop())

function popsUp(category: Category): boolean {
  return prefs.data.value?.categories.find((c) => c.key === category)?.push ?? true
}

const openInbox = (query?: Record<string, string>) =>
  void router.push({ name: 'notifications', params: { workspaceId: props.workspaceId }, query })

interface Arrival {
  id: string
  title: string
  body: string
  icon: string
  level: NotificationLevel
  open: () => void
}

const SHORT = 120
const shorten = (text: string) => (text.length > SHORT ? `${text.slice(0, SHORT)}…` : text)

function arrivals({ notifications, announcements }: Arrivals): Arrival[] {
  return [
    ...notifications
      .filter((n) => popsUp(n.category))
      .map((n) => ({
        id: n.id,
        title: titleOf(n),
        body: detailOf(n),
        icon: CATEGORY_ICONS[n.category],
        level: n.level,
        open: () => {
          void live.markRead([n.id])
          if (n.link) openLink(router, n.link, props.workspaceId)
          else openInbox()
        },
      })),
    ...(popsUp('announcement') ? announcements : []).map((a) => ({
      id: a.id,
      title: t('notifications.relay.newAnnouncement', { title: a.title }),
      body: shorten(a.body),
      icon: CATEGORY_ICONS.announcement,
      level: a.level,
      open: () => openInbox({ tab: 'announcements' }),
    })),
  ]
}

const inFront = () => globalThis.document?.visibilityState === 'visible' && globalThis.document.hasFocus()

function showCard({ id, title, body, icon, level, open }: Arrival) {
  showNotice({
    id: `notification:${id}`,
    title,
    text: body || undefined,
    icon,
    seconds: SECONDS[level],
    actions: [{ label: t('notifications.relay.view'), main: true, run: open }, { label: t('common.ok') }],
  })
}

const stopListening = live.onArrival((news) => {
  const items = arrivals(news)
  const shown = items.slice(0, SHOWN_AT_ONCE)
  const more = items.length - shown.length
  if (inFront()) {
    shown.forEach(showCard)
    return
  }
  if (!device.canShow()) return
  for (const item of shown) systemNotifications.show({ title: item.title, body: item.body, tag: item.id, onClick: item.open })
  if (more) systemNotifications.show({ title: 'ThingPrism', body: t('notifications.relay.more', { count: more }), tag: 'thingprism-more' })
})
onBeforeUnmount(stopListening)

// The number on the app's icon is the bell's: what still has to be done, not how much there is to read.
const todo = useTodo(() => props.workspaceId)
watch(todo.count, (count) => void systemNotifications.setBadge(count), { immediate: true })
useLiveQueries({ what: TODO_AREAS, keys: () => [['todo', props.workspaceId]] })
onBeforeUnmount(() => void systemNotifications.setBadge(0))

const popup = computed(() => live.announcements.find((a) => a.display === 'popup' && !a.read))
</script>

<template>
  <AnnouncementSheet :announcement="popup" :workspace-id="workspaceId" @acknowledge="popup && live.readAnnouncement(popup.id)" />
</template>
