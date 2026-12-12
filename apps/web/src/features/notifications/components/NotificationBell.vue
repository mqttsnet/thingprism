<script setup lang="ts">
import { IconBell, IconSettings } from '@tabler/icons-vue'
import { useQuery } from '@tanstack/vue-query'
import { NBadge, NButton, NEmpty, NPopover, NSkeleton, NTooltip } from 'naive-ui'
import { computed, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import { useRouter } from 'vue-router'

import { formatTimeIn } from '@/shared/lib/format'

import { fetchNotifications, openLink, type NotificationItem } from '../api'
import { LEVEL_ICON, levelColor, levelSoft } from '../levels'
import { useLiveNotifications } from '../live'

/** The bell in the top bar: unread count, the latest few, and the way to everything else. */
const props = defineProps<{ workspaceId: string }>()
const live = useLiveNotifications()
const { t, locale } = useI18n()
const router = useRouter()
const open = ref(false)
const tab = ref<'inbox' | 'announcements'>('inbox')

const recent = useQuery({
  queryKey: computed(() => ['notifications-recent', props.workspaceId, live.version]),
  queryFn: () => fetchNotifications(props.workspaceId, { limit: 8 }),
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
  open.value = false
  if (!item.read) void live.markRead([item.id])
  if (item.link) openLink(router, item.link, props.workspaceId)
  else go('notifications')
}
</script>

<template>
  <NPopover v-model:show="open" trigger="click" placement="bottom-end" :show-arrow="false" raw class="bell-popover">
    <template #trigger>
      <span>
        <NTooltip :disabled="open">
          <template #trigger>
            <NBadge :value="live.total" :max="99" :show="live.total > 0" :offset="[-6, 6]">
              <NButton quaternary circle :aria-label="label" data-testid="notification-bell">
                <template #icon><IconBell :size="21" stroke="1.6" /></template>
              </NButton>
            </NBadge>
          </template>
          {{ label }}
        </NTooltip>
      </span>
    </template>

    <div class="panel" data-testid="notification-panel">
      <header>
        <div class="tabs" role="tablist">
          <button type="button" role="tab" :aria-selected="tab === 'inbox'" :class="{ on: tab === 'inbox' }" @click="tab = 'inbox'">
            {{ t('notifications.bell.label') }}<span v-if="live.unread" class="count">{{ live.unread }}</span>
          </button>
          <button
            type="button"
            role="tab"
            :aria-selected="tab === 'announcements'"
            :class="{ on: tab === 'announcements' }"
            @click="tab = 'announcements'"
          >
            {{ t('notifications.announcements') }}<span v-if="live.unreadAnnouncements" class="count">{{ live.unreadAnnouncements }}</span>
          </button>
        </div>
        <NButton v-if="tab === 'inbox' && live.unread" text size="small" data-testid="notifications-read-all" @click="live.markRead('all')">
          {{ t('notifications.bell.readAll') }}
        </NButton>
      </header>

      <div class="list">
        <template v-if="tab === 'inbox'">
          <NSkeleton v-if="recent.isPending.value" text :repeat="4" class="pad" />
          <NEmpty v-else-if="!recent.data.value?.items.length" :description="t('notifications.noNotifications')" class="pad" />
          <button
            v-for="item in recent.data.value?.items ?? []"
            v-else
            :key="item.id"
            type="button"
            class="item"
            :class="{ unread: !item.read }"
            data-testid="notification-item"
            @click="pick(item)"
          >
            <span class="icon" :style="{ color: levelColor(item.level), background: levelSoft(item.level) }">
              <component :is="LEVEL_ICON[item.level]" :size="16" stroke="1.8" />
            </span>
            <span class="text">
              <strong>{{ item.title }}</strong>
              <span v-if="item.detail" class="tp-muted detail">{{ item.detail }}</span>
              <span class="tp-muted time">{{ formatTimeIn(locale, item.created_at) }}</span>
            </span>
            <span v-if="!item.read" class="dot" :aria-label="t('notifications.unread')" />
          </button>
        </template>
        <template v-else>
          <NEmpty v-if="!live.announcements.length" :description="t('notifications.noAnnouncements')" class="pad" />
          <button
            v-for="a in live.announcements"
            :key="a.id"
            type="button"
            class="item"
            :class="{ unread: !a.read }"
            @click="go('notifications', { tab: 'announcements' })"
          >
            <span class="icon" :style="{ color: levelColor(a.level), background: levelSoft(a.level) }">
              <component :is="LEVEL_ICON[a.level]" :size="16" stroke="1.8" />
            </span>
            <span class="text">
              <strong>{{ a.title }}</strong>
              <span v-if="a.body" class="tp-muted detail">{{ a.body }}</span>
              <span class="tp-muted time">{{ a.scope === 'system' ? t('notifications.systemAnnouncement') : a.author_name }} · {{ formatTimeIn(locale, a.starts_at) }}</span>
            </span>
            <span v-if="!a.read" class="dot" :aria-label="t('notifications.unread')" />
          </button>
        </template>
      </div>

      <footer>
        <NButton text size="small" @click="go('notifications', tab === 'announcements' ? { tab: 'announcements' } : undefined)">
          {{ t('notifications.viewAll') }}
        </NButton>
        <NButton text size="small" :aria-label="t('notifications.settings')" @click="go('settings-notifications')">
          <template #icon><IconSettings :size="16" /></template>
          {{ t('notifications.settings') }}
        </NButton>
      </footer>
    </div>
  </NPopover>
</template>

<style scoped>
.panel {
  width: min(380px, 92vw);
  border: 1px solid var(--tp-border);
  border-radius: 10px;
  background: var(--tp-surface);
  box-shadow: var(--tp-card-shadow);
  overflow: hidden;
}

header,
footer {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  padding: 10px 14px;
}

header {
  border-bottom: 1px solid var(--tp-border);
}

footer {
  border-top: 1px solid var(--tp-border);
}

.tabs {
  display: flex;
  gap: 4px;
}

.tabs button {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  height: 30px;
  padding: 0 10px;
  border: 0;
  border-radius: 6px;
  background: transparent;
  color: var(--tp-text-muted);
  font: inherit;
  font-weight: 600;
  cursor: pointer;
}

.tabs button.on {
  background: var(--tp-primary-soft);
  color: var(--tp-primary);
}

.count {
  min-width: 18px;
  padding: 0 5px;
  border-radius: 9px;
  background: var(--tp-primary);
  color: #fff;
  font-size: 11px;
  line-height: 18px;
  text-align: center;
}

.list {
  max-height: min(420px, 60vh);
  overflow-y: auto;
}

.pad {
  padding: 24px 16px;
}

.item {
  position: relative;
  display: flex;
  align-items: flex-start;
  gap: 10px;
  width: 100%;
  padding: 12px 28px 12px 14px;
  border: 0;
  border-bottom: 1px solid var(--tp-border);
  background: transparent;
  color: var(--tp-text);
  font: inherit;
  text-align: left;
  cursor: pointer;
}

.item:last-child {
  border-bottom: 0;
}

.item:hover,
.item:focus-visible {
  background: var(--tp-page);
  outline: none;
}

.icon {
  flex: none;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 28px;
  height: 28px;
  border-radius: 50%;
}

.text {
  display: grid;
  gap: 2px;
  min-width: 0;
}

.text strong {
  font-size: 13px;
  font-weight: 600;
}

.item:not(.unread) .text strong {
  font-weight: 500;
}

.detail {
  display: -webkit-box;
  -webkit-line-clamp: 2;
  -webkit-box-orient: vertical;
  overflow: hidden;
  font-size: 12px;
  white-space: pre-line;
}

.time {
  font-size: 12px;
}

.dot {
  position: absolute;
  top: 18px;
  right: 14px;
  width: 8px;
  height: 8px;
  border-radius: 50%;
  background: var(--tp-primary);
}
</style>
