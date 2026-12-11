<script setup lang="ts">
import { IconSettings, IconTrash } from '@tabler/icons-vue'
import { useInfiniteQuery } from '@tanstack/vue-query'
import { NButton, NEmpty, NSelect, NSkeleton, NTabPane, NTabs, useMessage } from 'naive-ui'
import { computed, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'

import { useWorkspace } from '@/app/useWorkspace'
import { errorText } from '@/shared/api/client'
import { formatDateTime, formatTime } from '@/shared/lib/format'
import PageHeader from '@/shared/ui/PageHeader.vue'

import { deleteNotification, fetchNotifications, openLink, usePreferences, type Category, type NotificationItem } from '../api'
import AnnouncementItem from '../components/AnnouncementItem.vue'
import { LEVEL_ICON, levelColor, levelSoft } from '../levels'
import { useLiveNotifications } from '../live'

/** 通知: everything addressed to me in this workspace, and the announcements in effect. */
const { workspaceId, workspace } = useWorkspace()
const route = useRoute()
const router = useRouter()
const message = useMessage()
const live = useLiveNotifications()
const prefs = usePreferences(workspaceId)

type Tab = 'all' | 'unread' | 'announcements'
const tab = ref<Tab>(route.query.tab === 'announcements' ? 'announcements' : 'all')
watch(
  () => route.query.tab,
  (value) => {
    if (value === 'announcements') tab.value = 'announcements'
  },
)
const category = ref<Category | 'all'>('all')
const categoryOptions = computed(() => [
  { label: '全部类别', value: 'all' },
  ...(prefs.data.value?.categories ?? []).map((c) => ({ label: c.label, value: c.key })),
])
const categoryLabel = computed(() => Object.fromEntries((prefs.data.value?.categories ?? []).map((c) => [c.key, c.label])))

const pages = useInfiniteQuery({
  queryKey: computed(() => ['notifications', workspaceId.value, tab.value, category.value, live.version]),
  queryFn: ({ pageParam }) =>
    fetchNotifications(workspaceId.value, {
      unread_only: tab.value === 'unread',
      category: category.value === 'all' ? null : category.value,
      before: pageParam,
      limit: 30,
    }),
  initialPageParam: null as string | null,
  getNextPageParam: (last) => (last.has_more ? (last.items.at(-1)?.id ?? null) : null),
  enabled: computed(() => tab.value !== 'announcements'),
})
const items = computed(() => pages.data.value?.pages.flatMap((p) => p.items) ?? [])

function pick(item: NotificationItem) {
  if (!item.read) void live.markRead([item.id])
  if (item.link) openLink(router, item.link, workspaceId.value)
}

async function remove(item: NotificationItem) {
  try {
    await deleteNotification(workspaceId.value, item.id)
    await live.refresh()
    live.version += 1
  } catch (error) {
    message.error(errorText(error, '删除失败'))
  }
}
</script>

<template>
  <PageHeader title="通知" :trail="[workspace?.name ?? '']" description="和你有关的事都在这里。哪些要弹出提醒、发邮件，在通知设置里选。">
    <template #actions>
      <NButton v-if="live.unread" secondary data-testid="inbox-read-all" @click="live.markRead('all')">全部标为已读</NButton>
      <NButton quaternary @click="router.push({ name: 'settings-notifications', params: { workspaceId } })">
        <template #icon><IconSettings :size="18" /></template>
        通知设置
      </NButton>
    </template>
  </PageHeader>

  <div class="inbox">
    <div class="bar">
      <NTabs v-model:value="tab" type="segment" class="tabs" animated>
        <NTabPane name="all" tab="全部" />
        <NTabPane name="unread" :tab="live.unread ? `未读 ${live.unread}` : '未读'" />
        <NTabPane name="announcements" :tab="live.unreadAnnouncements ? `公告 ${live.unreadAnnouncements}` : '公告'" />
      </NTabs>
      <NSelect
        v-if="tab !== 'announcements'"
        v-model:value="category"
        :options="categoryOptions"
        class="category"
        aria-label="按类别筛选"
      />
    </div>

    <template v-if="tab === 'announcements'">
      <NEmpty v-if="!live.announcements.length" description="现在没有公告" class="empty" />
      <AnnouncementItem v-for="a in live.announcements" :key="a.id" :announcement="a" :workspace-id="workspaceId" />
    </template>
    <template v-else>
      <NSkeleton v-if="pages.isPending.value" text :repeat="6" />
      <NEmpty v-else-if="!items.length" :description="tab === 'unread' ? '没有未读通知' : '还没有通知'" class="empty" />
      <ul v-else class="list" data-testid="inbox">
        <li v-for="item in items" :key="item.id" :class="{ unread: !item.read }" data-testid="inbox-item">
          <button type="button" class="main" @click="pick(item)">
            <span class="icon" :style="{ color: levelColor(item.level), background: levelSoft(item.level) }">
              <component :is="LEVEL_ICON[item.level]" :size="18" stroke="1.8" />
            </span>
            <span class="text">
              <strong>{{ item.title }}</strong>
              <span v-if="item.detail" class="tp-muted">{{ item.detail }}</span>
              <span class="tp-muted small" :title="formatDateTime(item.created_at)">
                {{ categoryLabel[item.category] ?? item.category }} · {{ formatTime(item.created_at) }}
              </span>
            </span>
          </button>
          <span v-if="!item.read" class="dot" aria-label="未读" />
          <NButton quaternary circle size="small" aria-label="删除这条通知" @click="remove(item)">
            <template #icon><IconTrash :size="16" /></template>
          </NButton>
        </li>
      </ul>
      <div v-if="pages.hasNextPage.value" class="load-more">
        <NButton :loading="pages.isFetchingNextPage.value" @click="pages.fetchNextPage()">加载更早的</NButton>
      </div>
    </template>
  </div>
</template>

<style scoped>
.inbox {
  display: grid;
  gap: 12px;
  max-width: 860px;
}

.bar {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
}

.tabs {
  width: min(360px, 100%);
}

.category {
  width: 200px;
}

.empty {
  padding: 48px 0;
}

.list {
  margin: 0;
  padding: 0;
  list-style: none;
  border: 1px solid var(--tp-border);
  border-radius: var(--tp-radius);
  background: var(--tp-surface);
}

.list li {
  display: flex;
  align-items: center;
  gap: 8px;
  padding-right: 12px;
  border-bottom: 1px solid var(--tp-border);
}

.list li:last-child {
  border-bottom: 0;
}

.main {
  flex: 1;
  display: flex;
  align-items: flex-start;
  gap: 12px;
  min-width: 0;
  padding: 14px 16px;
  border: 0;
  background: transparent;
  color: var(--tp-text);
  font: inherit;
  text-align: left;
  cursor: pointer;
}

.icon {
  flex: none;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 32px;
  height: 32px;
  border-radius: 50%;
}

.text {
  display: grid;
  gap: 3px;
  min-width: 0;
  font-size: 13px;
  white-space: pre-line;
}

.text strong {
  font-size: 14px;
}

li:not(.unread) .text strong {
  font-weight: 500;
}

.small {
  font-size: 12px;
}

.dot {
  flex: none;
  width: 8px;
  height: 8px;
  border-radius: 50%;
  background: var(--tp-primary);
}

.load-more {
  display: flex;
  justify-content: center;
}
</style>
