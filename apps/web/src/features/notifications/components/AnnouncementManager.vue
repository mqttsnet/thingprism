<script setup lang="ts">
import { useQueryClient } from '@tanstack/vue-query'
import { computed, onMounted, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'

import { useMembers } from '@/features/team/api'
import { attempt } from '@/shared/api/attempt'
import { t } from '@/shared/i18n/text'
import { dateTimeText } from '@/shared/lib/time'
import ActionMenu, { type MenuAction } from '@/shared/ui/ActionMenu.vue'
import AsyncState from '@/shared/ui/AsyncState.vue'
import { confirm } from '@/shared/ui/dialogs'
import EmptyState from '@/shared/ui/EmptyState.vue'
import Icon from '@/shared/ui/Icon.vue'
import StatusDot from '@/shared/ui/StatusDot.vue'
import { toastDone } from '@/shared/ui/toast'
import UiButton from '@/shared/ui/UiButton.vue'

import { endedNow } from '../announcementForm'
import { deleteAnnouncement, saveAnnouncement, useManagedAnnouncements, type AnnouncementScope, type ManagedAnnouncement } from '../api'
import { LEVEL_TONES } from '../levels'
import { useLiveNotifications } from '../live'
import { audienceText } from '../texts'
import AnnouncementSheetForm from './AnnouncementSheetForm.vue'

/**
 * Publish, edit, end and withdraw announcements: a workspace's (admins), or the whole server's
 * (super admins). Readers see them at the bell, in the inbox, and as a banner or dialog.
 */
const props = defineProps<{ scope: AnnouncementScope; workspaceId: string }>()
const client = useQueryClient()
const route = useRoute()
const router = useRouter()
const live = useLiveNotifications()
const list = useManagedAnnouncements(props.scope, () => props.workspaceId)
const members = useMembers(() => props.workspaceId)

const open = ref(false)
const editing = ref<ManagedAnnouncement | null>(null)
const names = computed(() => Object.fromEntries((members.data.value ?? []).map((m) => [m.user_id, m.display_name])))

function write(item: ManagedAnnouncement | null) {
  editing.value = item
  open.value = true
}

async function refresh() {
  await client.invalidateQueries({ queryKey: ['managed-announcements', props.scope] })
  await live.refresh()
}

function saved(isNew: boolean) {
  toastDone(t(isNew ? 'notifications.manager.published' : 'notifications.manager.updated'))
  void refresh()
}

async function endNow(item: ManagedAnnouncement) {
  const body = endedNow(item, new Date())
  if (!(await attempt(saveAnnouncement(props.scope, props.workspaceId, body, item.id), t('common.failed')))) return
  toastDone(t('notifications.manager.ended'))
  await refresh()
}

async function withdraw(item: ManagedAnnouncement) {
  const sure = await confirm({
    title: t('notifications.manager.withdrawTitle'),
    description: t('notifications.manager.withdrawText', { title: item.title }),
    action: t('notifications.manager.withdraw'),
  })
  if (!sure || !(await attempt(deleteAnnouncement(props.scope, props.workspaceId, item.id), t('common.failed')))) return
  toastDone(t('notifications.manager.withdrawn'))
  await refresh()
}

const actionsOf = (item: ManagedAnnouncement): MenuAction[] => [
  { key: 'edit', icon: 'edit', label: t('notifications.manager.edit'), run: () => write(item) },
  ...(item.status === 'active' ? [{ key: 'end', icon: 'stop', label: t('notifications.manager.endNow'), run: () => void endNow(item) }] : []),
  { key: 'withdraw', icon: 'trash', label: t('notifications.manager.withdraw'), run: () => void withdraw(item) },
]

/** Facts beside each other: its state, who gets it, from when to when, how many have read it. */
const factsOf = (item: ManagedAnnouncement) =>
  [
    t(`notifications.status.${item.status}`),
    t(`notifications.displays.${item.display}.label`),
    audienceText(item, names.value),
    dateTimeText(item.starts_at),
    item.ends_at ? t('notifications.until', { time: dateTimeText(item.ends_at) }) : '',
    t('notifications.manager.readCount', { count: item.read_count }),
  ]
    .filter(Boolean)
    .join(' · ')

onMounted(() => {
  if (!route.query.new) return
  write(null)
  void router.replace({ query: { ...route.query, new: undefined } })
})
</script>

<template>
  <div class="manager">
    <div class="head">
      <p class="tp-sub">{{ t(scope === 'system' ? 'notifications.manager.introSystem' : 'notifications.manager.introWorkspace') }}</p>
      <UiButton kind="primary" icon="plus" data-testid="announcement-new" @click="write(null)">{{ t('notifications.publish') }}</UiButton>
    </div>
    <AsyncState :query="list" :what="t('notifications.announcements')">
      <EmptyState v-if="!list.data.value?.length" icon="file" :title="t('notifications.manager.empty')" />
      <ul v-else>
        <li v-for="item in list.data.value" :key="item.id" data-testid="managed-announcement">
          <StatusDot :tone="item.status === 'ended' ? 'off' : LEVEL_TONES[item.level]" />
          <span class="words">
            <b>{{ item.title }} <Icon v-if="item.pinned" name="pin" :size="15" :aria-label="t('notifications.pinned')" /></b>
            <span v-if="item.body" class="body">{{ item.body }}</span>
            <span class="tp-sub">{{ factsOf(item) }}</span>
          </span>
          <ActionMenu :actions="actionsOf(item)" :label="t('notifications.manager.more', { title: item.title })" />
        </li>
      </ul>
    </AsyncState>
    <AnnouncementSheetForm v-model:open="open" :scope="scope" :workspace-id="workspaceId" :item="editing" @saved="saved" />
  </div>
</template>

<style scoped>
.manager {
  max-width: 760px;
  padding: 8px 6px 24px 4px;
}

.head {
  display: flex;
  align-items: center;
  gap: 16px;
  margin-bottom: 12px;
}

.head p {
  flex: 1;
}

li {
  display: flex;
  align-items: center;
  gap: 14px;
  min-height: 62px;
  padding: 9px 0;
  border-bottom: 1px solid var(--tp-border);
}

li:last-child {
  border-bottom: 0;
}

.words {
  display: grid;
  flex: 1;
  gap: 2px;
  min-width: 0;
}

b {
  font-weight: 550;
}

b .icon {
  display: inline-block;
  color: var(--tp-text-muted);
  vertical-align: -2px;
}

.body {
  display: -webkit-box;
  overflow: hidden;
  -webkit-box-orient: vertical;
  -webkit-line-clamp: 2;
  line-clamp: 2;
  white-space: pre-line;
}
</style>
