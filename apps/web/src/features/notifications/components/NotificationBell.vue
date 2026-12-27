<script setup lang="ts">
import { useQuery } from '@tanstack/vue-query'
import { computed, ref } from 'vue'
import { useRouter } from 'vue-router'

import { t } from '@/shared/i18n/text'
import { sinceText } from '@/shared/lib/time'
import { useNow } from '@/shared/lib/useNow'
import AsyncState from '@/shared/ui/AsyncState.vue'
import IconButton from '@/shared/ui/IconButton.vue'
import Popover from '@/shared/ui/Popover.vue'
import StatusDot from '@/shared/ui/StatusDot.vue'
import UiButton from '@/shared/ui/UiButton.vue'

import { fetchNotifications, openLink, type NotificationItem } from '../api'
import { CATEGORY_ICONS } from '../levels'
import { useLiveNotifications } from '../live'
import NotificationRow from './NotificationRow.vue'

/** The bell in the top bar: whether there is news, the latest few, and the way to everything else. */
const props = defineProps<{ workspaceId: string }>()

const LATEST = 6
const live = useLiveNotifications()
const router = useRouter()
const now = useNow()
const open = ref(false)
const button = ref<InstanceType<typeof IconButton> | null>(null)
const anchor = computed(() => (button.value?.$el as HTMLElement | undefined) ?? null)

const recent = useQuery({
  queryKey: computed(() => ['notifications-recent', props.workspaceId, live.version]),
  queryFn: () => fetchNotifications(props.workspaceId, { limit: LATEST }),
  enabled: open,
  staleTime: 5_000,
})
const label = computed(() =>
  live.total ? t('notifications.bell.labelUnread', { count: live.total }) : t('notifications.bell.label'),
)

function go(name: string, query?: Record<string, string>) {
  open.value = false
  void router.push({ name, params: { workspaceId: props.workspaceId }, query })
}

function pick(item: NotificationItem) {
  if (!item.read) void live.markRead([item.id])
  if (!item.link) return go('notifications')
  open.value = false
  openLink(router, item.link, props.workspaceId)
}
</script>

<template>
  <span class="bell">
    <IconButton ref="button" icon="bell" :label="label" :aria-expanded="open" aria-haspopup="dialog" data-testid="notification-bell" @click="open = !open" />
    <StatusDot v-if="live.total" tone="warn" class="dot" />
  </span>
  <Popover v-model:open="open" :anchor="anchor" :label="t('notifications.title')">
    <header>
      <b>{{ t('notifications.title') }}</b>
      <UiButton v-if="live.unread" kind="link" data-testid="notifications-read-all" @click="live.markRead('all')">
        {{ t('notifications.bell.readAll') }}
      </UiButton>
      <UiButton kind="link" @click="go('notifications')">{{ t('notifications.viewAll') }}</UiButton>
    </header>
    <NotificationRow
      v-for="a in live.announcements.filter((item) => !item.read)"
      :key="a.id"
      icon="file"
      :title="a.title"
      :detail="a.author_name"
      :when="sinceText(a.starts_at, now)"
      unread
      @click="go('notifications', { tab: 'announcements' })"
    />
    <AsyncState :query="recent" :what="t('notifications.title')">
      <p v-if="!recent.data.value?.items.length" class="tp-sub none">{{ t('notifications.noNotifications') }}</p>
      <NotificationRow
        v-for="item in recent.data.value?.items ?? []"
        :key="item.id"
        :icon="CATEGORY_ICONS[item.category]"
        :title="item.title"
        :detail="item.detail"
        :when="sinceText(item.created_at, now)"
        :unread="!item.read"
        data-testid="notification-item"
        @click="pick(item)"
      />
    </AsyncState>
  </Popover>
</template>

<style scoped>
.bell {
  position: relative;
}

.dot {
  position: absolute;
  top: 7px;
  right: 7px;
  pointer-events: none;
}

header {
  display: flex;
  align-items: center;
  gap: 14px;
  min-height: 30px;
  padding: 6px 8px 4px 12px;
}

header b {
  flex: 1;
  font-weight: 600;
}

.none {
  padding: 14px 12px;
}
</style>
