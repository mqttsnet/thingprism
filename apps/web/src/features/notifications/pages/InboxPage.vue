<script setup lang="ts">
import { useInfiniteQuery } from '@tanstack/vue-query'
import { computed } from 'vue'
import { useRouter } from 'vue-router'

import { useWorkspace } from '@/app/useWorkspace'
import { attempt } from '@/shared/api/attempt'
import { t } from '@/shared/i18n/text'
import { sinceText } from '@/shared/lib/time'
import { useNow } from '@/shared/lib/useNow'
import { useQueryParam } from '@/shared/lib/useQueryParam'
import AsyncState from '@/shared/ui/AsyncState.vue'
import EmptyState from '@/shared/ui/EmptyState.vue'
import IconButton from '@/shared/ui/IconButton.vue'
import PageHead from '@/shared/ui/PageHead.vue'
import { RowOf } from '@/shared/ui/row'
import Segmented from '@/shared/ui/Segmented.vue'
import UiButton from '@/shared/ui/UiButton.vue'

import { deleteNotification, fetchNotifications, openLink, type NotificationItem } from '../api'
import AnnouncementItem from '../components/AnnouncementItem.vue'
import NotificationRow from '../components/NotificationRow.vue'
import { CATEGORY_ICONS } from '../levels'
import { useLiveNotifications } from '../live'
import { detailOf, titleOf } from '../texts'

/** 通知: everything addressed to me in this workspace, and the announcements in effect. */
type Tab = 'all' | 'unread' | 'announcements'

const PAGE = 30
const { workspaceId } = useWorkspace()
const router = useRouter()
const live = useLiveNotifications()
const now = useNow()

const param = useQueryParam<Tab>('tab')
const tabs = computed(() => [
  { value: 'all' as Tab, label: t('notifications.inbox.all') },
  { value: 'unread' as Tab, label: t('notifications.unread') },
  { value: 'announcements' as Tab, label: t('notifications.announcements') },
])
const tab = computed<Tab>({
  get: () => tabs.value.find((o) => o.value === param.value)?.value ?? 'all',
  set: (value) => (param.value = value === 'all' ? null : value),
})

const pages = useInfiniteQuery({
  queryKey: computed(() => ['notifications', workspaceId.value, tab.value, live.version]),
  queryFn: ({ pageParam }) =>
    fetchNotifications(workspaceId.value, { unread_only: tab.value === 'unread', before: pageParam, limit: PAGE }),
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
  if (await attempt(deleteNotification(workspaceId.value, item.id), t('notifications.inbox.deleteFailed'))) {
    await live.refresh()
    live.version += 1
  }
}
</script>

<template>
  <PageHead :title="t('notifications.title')">
    <Segmented v-model="tab" :options="tabs" :label="t('notifications.title')" />
    <UiButton v-if="live.unread" data-testid="inbox-read-all" @click="live.markRead('all')">{{ t('notifications.inbox.readAll') }}</UiButton>
    <IconButton
      icon="sliders"
      :label="t('notifications.settings.title')"
      @click="router.push({ name: 'settings-notifications', params: { workspaceId } })"
    />
  </PageHead>

  <div :key="tab" class="tp-scroll list">
    <template v-if="tab === 'announcements'">
      <EmptyState v-if="!live.announcements.length" icon="file" :title="t('notifications.noAnnouncements')" />
      <AnnouncementItem v-for="a in live.announcements" :key="a.id" :announcement="a" :workspace-id="workspaceId" />
    </template>
    <AsyncState v-else :query="pages" :what="t('notifications.title')">
      <EmptyState
        v-if="!items.length"
        icon="bell"
        :title="t(tab === 'unread' ? 'notifications.inbox.noUnread' : 'notifications.noNotifications')"
      />
      <ul v-else data-testid="inbox">
        <li v-for="item in items" :key="item.id" data-testid="inbox-item">
          <NotificationRow
            :icon="CATEGORY_ICONS[item.category]"
            :title="titleOf(item)"
            :detail="detailOf(item)"
            :when="sinceText(item.created_at, now)"
            :unread="!item.read"
            @click="pick(item)"
          />
          <RowOf :name="titleOf(item)"><IconButton icon="trash" :label="t('notifications.inbox.delete')" @click="remove(item)" /></RowOf>
        </li>
      </ul>
      <UiButton v-if="pages.hasNextPage.value" :loading="pages.isFetchingNextPage.value" class="more" @click="pages.fetchNextPage()">
        {{ t('notifications.inbox.loadMore') }}
      </UiButton>
    </AsyncState>
  </div>
</template>

<style scoped>
.list {
  max-width: 760px;
  margin-top: 10px;
}

li {
  display: flex;
  align-items: center;
  gap: 4px;
}

.more {
  margin: 14px auto 0;
}
</style>
