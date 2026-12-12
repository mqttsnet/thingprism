<script setup lang="ts">
import { NButton, NModal, NTag, useNotification } from 'naive-ui'
import { computed, h, onBeforeUnmount, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import { useRouter } from 'vue-router'

import { formatDateTimeIn } from '@/shared/lib/format'
import { systemNotifications } from '@/shared/native/notifications'

import { openLink, usePreferences, type Category, type NotificationLevel } from '../api'
import { useDeviceNotifications } from '../device'
import { useLiveNotifications, type Arrivals } from '../live'

/**
 * Lives as long as the workspace shell: keeps the live state polling, pops up what arrives (a toast
 * when the window is in front, a system notification when it is not), puts the unread count on the
 * Dock or taskbar icon, and opens announcements that ask for a dialog.
 */
const props = defineProps<{ workspaceId: string }>()
const live = useLiveNotifications()
const device = useDeviceNotifications()
const toast = useNotification()
const { t, locale } = useI18n()
const router = useRouter()
const prefs = usePreferences(() => props.workspaceId)

const SHOWN_AT_ONCE = 3

watch(() => props.workspaceId, (id) => live.start(id), { immediate: true })
onBeforeUnmount(() => live.stop())

function popsUp(category: Category): boolean {
  return prefs.data.value?.categories.find((c) => c.key === category)?.push ?? true
}

interface Arrival {
  id: string
  title: string
  body: string
  level: NotificationLevel
  open: () => void
}

function arrivals({ notifications, announcements }: Arrivals): Arrival[] {
  const list: Arrival[] = notifications
    .filter((n) => popsUp(n.category))
    .map((n) => ({
      id: n.id,
      title: n.title,
      body: n.detail,
      level: n.level,
      open: () => {
        void live.markRead([n.id])
        if (n.link) openLink(router, n.link, props.workspaceId)
        else void router.push({ name: 'notifications', params: { workspaceId: props.workspaceId } })
      },
    }))
  if (popsUp('announcement')) {
    for (const a of announcements) {
      list.push({
        id: a.id,
        title: t('notifications.relay.newAnnouncement', { title: a.title }),
        body: a.body.length > 120 ? `${a.body.slice(0, 120)}…` : a.body,
        level: a.level,
        open: () =>
          void router.push({ name: 'notifications', params: { workspaceId: props.workspaceId }, query: { tab: 'announcements' } }),
      })
    }
  }
  return list
}

function inFront(): boolean {
  return globalThis.document?.visibilityState === 'visible' && globalThis.document.hasFocus()
}

function showToast(item: Arrival) {
  const handle = toast.create({
    type: item.level,
    title: item.title,
    content: item.body || undefined,
    duration: item.level === 'error' ? 15_000 : 8_000,
    keepAliveOnHover: true,
    action: () =>
      h(
        NButton,
        {
          size: 'small',
          secondary: true,
          onClick: () => {
            item.open()
            handle.destroy()
          },
        },
        { default: () => t('notifications.relay.view') },
      ),
  })
}

const stopListening = live.onArrival((news) => {
  const items = arrivals(news)
  if (!items.length) return
  const shown = items.slice(0, SHOWN_AT_ONCE)
  const more = items.length - shown.length
  if (inFront()) {
    shown.forEach(showToast)
    if (more) {
      showToast({
        id: 'more',
        title: t('notifications.relay.more', { count: more }),
        body: '',
        level: 'info',
        open: () => void router.push({ name: 'notifications', params: { workspaceId: props.workspaceId } }),
      })
    }
    return
  }
  if (!device.canShow()) return
  for (const item of shown) {
    systemNotifications.show({ title: item.title, body: item.body, tag: item.id, onClick: item.open })
  }
  if (more) systemNotifications.show({ title: 'ThingPrism', body: t('notifications.relay.more', { count: more }), tag: 'thingprism-more' })
})
onBeforeUnmount(stopListening)

watch(() => live.total, (count) => void systemNotifications.setBadge(count), { immediate: true })
onBeforeUnmount(() => void systemNotifications.setBadge(0))

// ---------------------------------------------------------------- announcements shown as a dialog

const popup = computed(() => live.announcements.find((a) => a.display === 'popup' && !a.read))

function acknowledge() {
  if (popup.value) void live.readAnnouncement(popup.value.id)
}

function follow() {
  if (!popup.value) return
  const link = popup.value.link
  acknowledge()
  openLink(router, link, props.workspaceId)
}
</script>

<template>
  <NModal
    :show="!!popup"
    preset="card"
    :title="popup?.title"
    :closable="false"
    :mask-closable="false"
    :close-on-esc="false"
    style="width: min(560px, 94vw)"
    data-testid="announcement-popup"
  >
    <template v-if="popup">
      <div class="meta">
        <NTag size="small" :type="popup.level" :bordered="false">
          {{ popup.scope === 'system' ? t('notifications.systemAnnouncement') : t('notifications.announcement') }}
        </NTag>
        <span class="tp-muted">{{ popup.author_name }} · {{ formatDateTimeIn(locale, popup.starts_at) }}</span>
      </div>
      <p v-if="popup.body" class="body">{{ popup.body }}</p>
    </template>
    <template #footer>
      <div class="actions">
        <NButton v-if="popup?.link" secondary @click="follow">{{ popup.link_label || t('notifications.viewDetails') }}</NButton>
        <NButton type="primary" data-testid="announcement-acknowledge" @click="acknowledge">{{ t('notifications.relay.acknowledge') }}</NButton>
      </div>
    </template>
  </NModal>
</template>

<style scoped>
.meta {
  display: flex;
  align-items: center;
  gap: 10px;
  margin-bottom: 12px;
  font-size: 13px;
}

.body {
  margin: 0;
  white-space: pre-wrap;
  line-height: 1.7;
}

.actions {
  display: flex;
  justify-content: flex-end;
  gap: 8px;
}
</style>
