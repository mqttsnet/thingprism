<script setup lang="ts">
import { useQuery } from '@tanstack/vue-query'
import { computed, onBeforeUnmount, ref, watch } from 'vue'
import { useRouter } from 'vue-router'

import { t } from '@/shared/i18n/text'
import { sinceText } from '@/shared/lib/time'
import { useNow } from '@/shared/lib/useNow'
import AsyncState from '@/shared/ui/AsyncState.vue'
import IconButton from '@/shared/ui/IconButton.vue'
import { closeNotice, notices, noticesHeld } from '@/shared/ui/notices'
import Popover from '@/shared/ui/Popover.vue'
import StatusDot from '@/shared/ui/StatusDot.vue'
import UiButton from '@/shared/ui/UiButton.vue'

import { fetchNotifications, openLink, type NotificationItem } from '../api'
import { CARD, CATEGORY_ICONS } from '../levels'
import { useLiveNotifications } from '../live'
import { detailOf, titleOf } from '../texts'
import { useTodo, type Todo } from '../todo'
import { useTodoActions } from '../useTodoActions'
import NotificationRow from './NotificationRow.vue'
import TodoRow from './TodoRow.vue'

/**
 * The bell in the top bar. Its number is what still has to be done, also after everything was marked
 * as read; news alone is only a dot. The panel has the open matters first, each with its button, then
 * the latest news.
 */
const props = defineProps<{ workspaceId: string }>()

const LATEST = 6
const live = useLiveNotifications()
const router = useRouter()
const now = useNow()
const open = ref(false)
const button = ref<InstanceType<typeof IconButton> | null>(null)
const anchor = computed(() => (button.value?.$el as HTMLElement | undefined) ?? null)

// The cards would lie on the panel, which says the same: those about notifications go, others wait.
watch(open, (is) => {
  noticesHeld.value = is
  if (is) for (const { id } of notices.value) if (id.startsWith(CARD)) closeNotice(id)
})
onBeforeUnmount(() => (noticesHeld.value = false))

const recent = useQuery({
  queryKey: computed(() => ['notifications-recent', props.workspaceId, live.version]),
  queryFn: () => fetchNotifications(props.workspaceId, { limit: LATEST * 2 }),
  enabled: open,
  staleTime: 5_000,
})
const todo = useTodo(() => props.workspaceId)
const { run } = useTodoActions()
const label = computed(() => {
  if (todo.count.value) return t('notifications.bell.labelTodo', { count: todo.count.value })
  return live.total ? t('notifications.bell.labelUnread', { count: live.total }) : t('notifications.bell.label')
})
const news = computed(() => live.announcements.filter((item) => !item.read))
/** What still waits stands above with its button; the news does not say it a second time. */
const latest = computed(() => {
  const waiting = new Set(todo.items.value.map((item) => item.id))
  return (recent.data.value?.items ?? []).filter((item) => !item.matter || !waiting.has(item.matter)).slice(0, LATEST)
})
const nothingNew = computed(() => !news.value.length && !latest.value.length)

function go(name: string, query?: Record<string, string>) {
  open.value = false
  void router.push({ name, params: { workspaceId: props.workspaceId }, query })
}

function settle(item: Todo) {
  // Ticking something off leads nowhere: the next one may be ticked off as well.
  if (item.action !== 'done') open.value = false
  void run(item)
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
    <span v-if="todo.count.value" class="count" aria-hidden="true" data-testid="todo-count">{{ todo.count.value > 99 ? '99+' : todo.count.value }}</span>
    <StatusDot v-else-if="live.total" tone="warn" class="dot" />
  </span>
  <Popover v-model:open="open" :anchor="anchor" :label="t('notifications.title')" :width="392">
    <div class="head">
      <b>{{ t('notifications.title') }}</b>
      <UiButton v-if="live.unread" kind="link" data-testid="notifications-read-all" @click="live.markRead('all')">
        {{ t('notifications.bell.readAll') }}
      </UiButton>
    </div>

    <AsyncState :query="todo" :what="t('notifications.todo.title')">
      <h3 class="tp-sub">
        {{ todo.count.value ? t('notifications.todo.count', { count: todo.count.value }) : t('notifications.todo.none') }}
      </h3>
      <TodoRow v-for="item in todo.items.value" :key="item.id" :item="item" :now="now" @run="settle(item)" />
    </AsyncState>

    <h3 class="tp-sub">{{ t('notifications.recent') }}</h3>
    <NotificationRow
      v-for="a in news"
      :key="a.id"
      icon="file"
      :title="a.title"
      :detail="a.author_name"
      :when="sinceText(a.starts_at, now)"
      unread
      @click="go('notifications', { tab: 'announcements' })"
    />
    <AsyncState :query="recent" :what="t('notifications.title')">
      <p v-if="nothingNew" class="tp-sub none">{{ t('notifications.noNotifications') }}</p>
      <NotificationRow
        v-for="item in latest"
        :key="item.id"
        :icon="CATEGORY_ICONS[item.category]"
        :title="titleOf(item)"
        :detail="detailOf(item)"
        :when="sinceText(item.created_at, now)"
        :unread="!item.read"
        data-testid="notification-item"
        @click="pick(item)"
      />
    </AsyncState>
    <div v-if="recent.data.value?.items.length || news.length" class="foot">
      <UiButton kind="link" @click="go('notifications')">{{ t('notifications.viewAll') }}</UiButton>
    </div>
  </Popover>
</template>

<style scoped>
.bell {
  position: relative;
}

.count {
  position: absolute;
  top: 1px;
  right: 1px;
  min-width: 16px;
  height: 16px;
  padding: 0 4px;
  border-radius: 9px;
  background: var(--tp-warning-fill);
  color: var(--tp-badge-text);
  font-size: 10.5px;
  font-weight: 600;
  line-height: 16px;
  text-align: center;
  pointer-events: none;
}

.dot {
  position: absolute;
  top: 7px;
  right: 7px;
  pointer-events: none;
}

.head {
  display: flex;
  align-items: center;
  gap: 14px;
  min-height: 30px;
  padding: 6px 8px 4px 12px;
}

.head b {
  flex: 1;
  font-weight: 600;
}

h3 {
  margin: 0;
  padding: 10px 12px 3px;
  font-weight: 400;
}

.none {
  padding: 8px 12px 12px;
}

.foot {
  padding: 6px 12px 4px;
}
</style>
