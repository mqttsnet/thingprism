<script setup lang="ts">
import { keepPreviousData, useQuery } from '@tanstack/vue-query'
import { NButton, NCard, NEmpty, NRadioButton, NRadioGroup, NSpin } from 'naive-ui'
import { computed, ref, watch } from 'vue'

import { ROLE_LABELS, type Role } from '@/app/navigation'
import { useWorkspace } from '@/app/useWorkspace'
import { platformById, usePlatforms } from '@/features/variants/api'
import { api, unwrap, type Schemas } from '@/shared/api/client'
import { formatDateTime } from '@/shared/lib/format'

/** The workspace's audit log, newest first, filtered by area. */
type Group = Schemas['AuditGroup']
const GROUPS: { key: Group | ''; label: string }[] = [
  { key: '', label: '全部' },
  { key: 'publish', label: '发布' },
  { key: 'account', label: '账号' },
  { key: 'member', label: '成员' },
  { key: 'proxy', label: '代理' },
  { key: 'runner', label: '执行节点' },
  { key: 'settings', label: '设置' },
]
const PAGE = 50

const { workspaceId } = useWorkspace()
const group = ref<Group | ''>('')
const page = ref(0)
watch(group, () => (page.value = 0))

const events = useQuery({
  queryKey: computed(() => ['audit', workspaceId.value, group.value, page.value]),
  queryFn: () =>
    unwrap(
      api.GET('/api/workspaces/{workspace_id}/audit', {
        params: {
          path: { workspace_id: workspaceId.value },
          query: { group: group.value || undefined, limit: PAGE, offset: page.value * PAGE },
        },
      }),
    ),
  placeholderData: keepPreviousData,
})
const items = computed(() => events.data.value?.items ?? [])
const pages = computed(() => Math.ceil((events.data.value?.total ?? 0) / PAGE))

const platforms = usePlatforms(workspaceId)
const yesNo = (yes: string, no: string) => (value: unknown) => (value ? yes : no)
/** How each detail reads; ids and unknown keys are left out. */
const DETAILS: Record<string, (value: unknown) => string> = {
  platform: (v) => platformById(platforms.data.value, String(v))?.name ?? String(v),
  account: (v) => `账号「${String(v)}」`,
  role: (v) => `角色：${ROLE_LABELS[v as Role] ?? String(v)}`,
  from: (v) => `原来：${ROLE_LABELS[v as Role] ?? String(v)}`,
  to: (v) => `改为：${ROLE_LABELS[v as Role] ?? String(v)}`,
  email: (v) => String(v),
  attempt: (v) => `第 ${String(v)} 次`,
  reason: (v) => String(v),
  logged_in: yesNo('已登录', '未登录'),
  published: yesNo('平台上已发布', '平台上没有发布'),
  ip: (v) => `出口 ${String(v)}`,
  location: (v) => String(v),
  scheduled_at: (v) => `计划 ${formatDateTime(String(v))}`,
  kind: (v) => ({ login: '登录', takeover: '接管', finish: '手动完成' })[String(v)] ?? String(v),
  name: (v) => String(v),
  message: (v) => String(v),
}

function details(event: Schemas['AuditEventOut']): string {
  return Object.entries(event.details ?? {})
    .filter(([key, value]) => key in DETAILS && value !== null && value !== '' && typeof value !== 'object')
    .map(([key, value]) => DETAILS[key]!(value))
    .join(' · ')
}
</script>

<template>
  <NCard size="small">
    <NRadioGroup v-model:value="group" size="small" class="groups">
      <NRadioButton v-for="g in GROUPS" :key="g.key" :value="g.key">{{ g.label }}</NRadioButton>
    </NRadioGroup>
    <NSpin :show="events.isFetching.value && !events.data.value">
      <NEmpty v-if="events.isSuccess.value && !items.length" description="还没有记录" />
      <ol v-else class="events">
        <li v-for="e in items" :key="e.id" data-testid="audit-row">
          <time class="tp-muted">{{ formatDateTime(e.created_at) }}</time>
          <span class="actor">{{ e.actor_name }}</span>
          <span class="action">{{ e.action_label }}</span>
          <span class="target">{{ e.target_label }}</span>
          <span v-if="details(e)" class="details tp-muted">{{ details(e) }}</span>
        </li>
      </ol>
    </NSpin>
    <div v-if="pages > 1" class="pager">
      <NButton size="small" :disabled="page === 0" @click="page--">上一页</NButton>
      <span class="tp-muted">{{ page + 1 }} / {{ pages }}</span>
      <NButton size="small" :disabled="page + 1 >= pages" @click="page++">下一页</NButton>
    </div>
  </NCard>
</template>

<style scoped>
.groups {
  margin-bottom: 12px;
}

.events {
  margin: 0;
  padding: 0;
  list-style: none;
}

.events li {
  display: flex;
  flex-wrap: wrap;
  align-items: baseline;
  gap: 4px 10px;
  padding: 8px 0;
  border-bottom: 1px solid var(--tp-border);
  font-size: 13px;
}

time {
  width: 150px;
  font-size: 12px;
}

.actor {
  font-weight: 600;
}

.target {
  color: var(--tp-text);
}

.details {
  flex-basis: 100%;
  padding-left: 160px;
  font-size: 12px;
}

.pager {
  display: flex;
  align-items: center;
  justify-content: center;
  gap: 12px;
  margin-top: 12px;
}
</style>
