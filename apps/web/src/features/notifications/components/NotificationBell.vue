<script setup lang="ts">
import { keepPreviousData, useQuery } from '@tanstack/vue-query'
import { computed, onBeforeUnmount, ref, watch } from 'vue'
import { useRouter } from 'vue-router'

import { t } from '@/shared/i18n/text'
import AsyncState from '@/shared/ui/AsyncState.vue'
import IconButton from '@/shared/ui/IconButton.vue'
import { closeNotice, notices, noticesHeld } from '@/shared/ui/notices'
import Popover from '@/shared/ui/Popover.vue'
import StatusDot from '@/shared/ui/StatusDot.vue'
import UiButton from '@/shared/ui/UiButton.vue'

import { fetchNotifications } from '../api'
import type { Entry } from '../entries'
import type { CardDo } from '../faces'
import { CARD } from '../levels'
import { useLiveNotifications } from '../live'
import { useNotices } from '../useNotices'
import { isQuiet } from '../useTodoActions'
import NoticeList from './NoticeList.vue'

/**
 * The bell in the top bar. Its number is what still has to be done; news alone is only a dot, which goes
 * when the panel is opened. In the panel are the open matters, each with its buttons, then what has happened.
 */
const props = defineProps<{ workspaceId: string }>()

const LATEST = 30
const live = useLiveNotifications()
const router = useRouter()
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
  queryFn: () => fetchNotifications(props.workspaceId, { limit: LATEST }),
  enabled: open,
  staleTime: 5_000,
  placeholderData: keepPreviousData,
})
const items = computed(() => recent.data.value?.items ?? [])
const { todo, todos, news, now, open: lead, act, putAway, clearAll } = useNotices(computed(() => props.workspaceId), items)

// What was on the screen was seen.
watch([open, items], ([is, shown]) => {
  const unread = is ? shown.filter((item) => !item.read).map((item) => item.id) : []
  if (unread.length) void live.markRead(unread)
})

const label = computed(() => {
  if (todo.count.value) return t('notifications.bell.labelTodo', { count: todo.count.value })
  return live.total ? t('notifications.bell.labelUnread', { count: live.total }) : t('notifications.bell.label')
})

function go() {
  open.value = false
  void router.push({ name: 'notifications', params: { workspaceId: props.workspaceId } })
}

function follow(entry: Entry) {
  open.value = false
  lead(entry)
}

function press(entry: Entry, what: CardDo) {
  // An answer leads nowhere, and there may be another question below it.
  if (!isQuiet(what) && what !== 'done' && what !== 'open_page') open.value = false
  act(entry, what)
}
</script>

<template>
  <span class="bell">
    <IconButton ref="button" icon="bell" :label="label" :aria-expanded="open" aria-haspopup="dialog" data-testid="notification-bell" @click="open = !open" />
    <span v-if="todo.count.value" class="count" aria-hidden="true" data-testid="todo-count">{{ todo.count.value > 99 ? '99+' : todo.count.value }}</span>
    <StatusDot v-else-if="live.total" tone="warn" class="dot" />
  </span>
  <Popover v-model:open="open" :anchor="anchor" :label="t('notifications.title')" :width="384" :height="680" glass>
    <div class="panel">
      <div class="head">
        <h2>{{ t('notifications.title') }}</h2>
        <UiButton v-if="news.length" kind="link" data-testid="notifications-clear" @click="clearAll">{{ t('notifications.clearAll') }}</UiButton>
      </div>
      <AsyncState :query="todo" :what="t('notifications.todo.title')">
        <AsyncState :query="recent" :what="t('notifications.title')">
          <NoticeList :todos="todos" :news="news" :now="now" :level="3" @open="follow" @act="press" @away="putAway" />
        </AsyncState>
      </AsyncState>
      <div class="foot">
        <UiButton kind="link" @click="go">{{ t('notifications.viewAll') }}</UiButton>
      </div>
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

/* A card on its way out makes nothing wider. */
.panel {
  overflow-x: clip;
  margin: 0 -4px;
  padding: 6px 8px 4px;
}

.head {
  display: flex;
  align-items: center;
  gap: 14px;
  min-height: 26px;
  padding: 0 6px;
}

h2 {
  flex: 1;
  font-size: 17px;
  font-weight: 650;
  letter-spacing: -0.01em;
}

.foot {
  display: grid;
  justify-items: center;
  padding: 12px 6px 4px;
}
</style>
