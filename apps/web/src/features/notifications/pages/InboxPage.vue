<script setup lang="ts">
import { keepPreviousData, useInfiniteQuery } from '@tanstack/vue-query'
import { computed, watch } from 'vue'
import { useRouter } from 'vue-router'

import { useWorkspace } from '@/app/useWorkspace'
import { t } from '@/shared/i18n/text'
import { useQueryParam } from '@/shared/lib/useQueryParam'
import AsyncState from '@/shared/ui/AsyncState.vue'
import EmptyState from '@/shared/ui/EmptyState.vue'
import IconButton from '@/shared/ui/IconButton.vue'
import PageHead from '@/shared/ui/PageHead.vue'
import Segmented from '@/shared/ui/Segmented.vue'
import UiButton from '@/shared/ui/UiButton.vue'

import { fetchNotifications } from '../api'
import AnnouncementItem from '../components/AnnouncementItem.vue'
import NoticeList from '../components/NoticeList.vue'
import { useLiveNotifications } from '../live'
import { useNotices } from '../useNotices'

/** 通知: the same as in the bell, all of it, and the announcements in effect. */
type Tab = 'all' | 'announcements'

const PAGE = 30
const { workspaceId } = useWorkspace()
const router = useRouter()
const live = useLiveNotifications()

const param = useQueryParam<Tab>('tab')
const tabs = computed(() => [
  { value: 'all' as Tab, label: t('notifications.title') },
  { value: 'announcements' as Tab, label: t('notifications.announcements') },
])
const tab = computed<Tab>({
  get: () => (param.value === 'announcements' ? param.value : 'all'),
  set: (value) => (param.value = value === 'all' ? null : value),
})

const pages = useInfiniteQuery({
  queryKey: computed(() => ['notifications', workspaceId.value, live.version]),
  queryFn: ({ pageParam }) => fetchNotifications(workspaceId.value, { before: pageParam, limit: PAGE }),
  initialPageParam: null as string | null,
  getNextPageParam: (last) => (last.has_more ? (last.items.at(-1)?.id ?? null) : null),
  enabled: computed(() => tab.value === 'all'),
  placeholderData: keepPreviousData,
})
const items = computed(() => pages.data.value?.pages.flatMap((p) => p.items) ?? [])
const { todo, todos, news, now, open, act, putAway, clearAll } = useNotices(workspaceId, items)

// What was on the screen was seen.
watch(
  items,
  (shown) => {
    const unread = shown.filter((item) => !item.read).map((item) => item.id)
    if (unread.length) void live.markRead(unread)
  },
  { immediate: true },
)
</script>

<template>
  <PageHead :title="t('notifications.title')">
    <Segmented v-model="tab" :options="tabs" :label="t('notifications.title')" />
    <UiButton v-if="tab === 'all' && news.length" data-testid="inbox-clear" @click="clearAll">{{ t('notifications.clearAll') }}</UiButton>
    <IconButton
      icon="sliders"
      :label="t('notifications.settings.title')"
      @click="router.push({ name: 'settings-notifications', params: { workspaceId } })"
    />
  </PageHead>

  <div :key="tab" class="tp-scroll">
    <div class="page">
      <template v-if="tab === 'announcements'">
        <EmptyState v-if="!live.announcements.length" icon="file" :title="t('notifications.noAnnouncements')" />
        <AnnouncementItem v-for="a in live.announcements" :key="a.id" :announcement="a" :workspace-id="workspaceId" />
      </template>
      <AsyncState v-else :query="todo" :what="t('notifications.todo.title')">
        <AsyncState :query="pages" :what="t('notifications.title')">
          <NoticeList :todos="todos" :news="news" :now="now" data-testid="inbox" @open="open" @act="act" @away="putAway" />
          <UiButton v-if="pages.hasNextPage.value" :loading="pages.isFetchingNextPage.value" class="more" @click="pages.fetchNextPage()">
            {{ t('notifications.inbox.loadMore') }}
          </UiButton>
        </AsyncState>
      </AsyncState>
    </div>
  </div>
</template>

<style scoped>
/* On the white of the page the cards are grey; in the bell they are white on glass. */
.page {
  --tp-notice: var(--tp-soft);
  --tp-notice-ring: var(--tp-soft);
  --tp-notice-shadow: none;

  overflow-x: clip;
  max-width: 620px;
  padding: 0 8px 24px;
}

.more {
  display: flex;
  margin: 14px auto 0;
}
</style>
