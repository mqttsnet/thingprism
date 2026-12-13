<script setup lang="ts">
import { useQuery } from '@tanstack/vue-query'
import { IconSpeakerphone } from '@tabler/icons-vue'
import { NButton, NSkeleton } from 'naive-ui'
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'
import { useRouter } from 'vue-router'

import { useWorkspace } from '@/app/useWorkspace'
import { joinSentences } from '@/shared/i18n'
import { formatTimeIn } from '@/shared/lib/format'

import { fetchNotifications, openLink, type NotificationItem } from '../api'
import { LEVEL_ICON, levelColor } from '../levels'
import { useLiveNotifications } from '../live'
import AnnouncementItem from './AnnouncementItem.vue'

/** 工作台 card: announcements in effect (pinned first) and the latest unread notifications. */
const props = defineProps<{ workspaceId: string }>()
const live = useLiveNotifications()
const router = useRouter()
const { isAdmin } = useWorkspace()
const { t, locale } = useI18n()

const unread = useQuery({
  queryKey: computed(() => ['notifications-unread-panel', props.workspaceId, live.version]),
  queryFn: () => fetchNotifications(props.workspaceId, { unread_only: true, limit: 4 }),
  staleTime: 5_000,
})

const shown = computed(() => live.announcements.slice(0, 3))

function pick(item: NotificationItem) {
  void live.markRead([item.id])
  if (item.link) openLink(router, item.link, props.workspaceId)
}
</script>

<template>
  <div class="panel" data-testid="announcements-panel">
    <NSkeleton v-if="!live.ready" text :repeat="3" />
    <template v-else>
      <AnnouncementItem v-for="a in shown" :key="a.id" :announcement="a" :workspace-id="workspaceId" clamp />
      <ul v-if="unread.data.value?.items.length" class="unread-list">
        <li v-for="item in unread.data.value.items" :key="item.id">
          <button type="button" @click="pick(item)">
            <component :is="LEVEL_ICON[item.level]" :size="16" stroke="1.8" :style="{ color: levelColor(item.level) }" />
            <span class="title">{{ item.title }}</span>
            <span class="tp-muted time">{{ formatTimeIn(locale, item.created_at) }}</span>
          </button>
        </li>
      </ul>
      <div v-if="!shown.length && !unread.data.value?.items.length" class="empty">
        <span class="badge"><IconSpeakerphone :size="22" stroke="1.6" /></span>
        <div>
          <strong>{{ t('notifications.panel.empty') }}</strong>
          <p class="tp-muted small">
            {{ joinSentences(locale, [t('notifications.panel.emptyText'), isAdmin && t('notifications.panel.emptyAdmin')]) }}
          </p>
        </div>
      </div>
      <div class="more">
        <NButton
          v-if="isAdmin"
          text
          size="small"
          @click="router.push({ name: 'settings-announcements', params: { workspaceId }, query: { new: '1' } })"
        >
          {{ t('notifications.publish') }}
        </NButton>
        <NButton text size="small" @click="router.push({ name: 'notifications', params: { workspaceId } })">
          {{ t('notifications.viewAll') }}
        </NButton>
      </div>
    </template>
  </div>
</template>

<style scoped>
/* minmax(0, 1fr): long one-line titles are cut with an ellipsis instead of widening the card. */
.panel {
  display: grid;
  grid-template-columns: minmax(0, 1fr);
  gap: 10px;
}

.unread-list {
  display: grid;
  grid-template-columns: minmax(0, 1fr);
  margin: 0;
  padding: 0;
  list-style: none;
}

.unread-list button {
  display: flex;
  align-items: center;
  gap: 8px;
  width: 100%;
  padding: 8px 2px;
  border: 0;
  border-bottom: 1px solid var(--tp-border);
  background: transparent;
  color: var(--tp-text);
  font: inherit;
  font-size: 13px;
  text-align: left;
  cursor: pointer;
}

.unread-list li:last-child button {
  border-bottom: 0;
}

.title {
  flex: 1;
  min-width: 0;
  overflow: hidden;
  white-space: nowrap;
  text-overflow: ellipsis;
}

.time {
  font-size: 12px;
  white-space: nowrap;
}

.empty {
  display: flex;
  align-items: center;
  gap: 12px;
}

.badge {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 44px;
  height: 44px;
  border-radius: 50%;
  background: var(--tp-secondary-soft);
  color: var(--tp-secondary);
  flex: none;
}

.small {
  margin: 2px 0 0;
  font-size: 12px;
}

.more {
  display: flex;
  justify-content: flex-end;
  gap: 16px;
}
</style>
