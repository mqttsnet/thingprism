<script setup lang="ts">
import { keepPreviousData, useQuery } from '@tanstack/vue-query'
import { NButton, NCard, NEmpty, NRadioButton, NRadioGroup, NSelect, NSpin, NTag } from 'naive-ui'
import { computed, ref, watch } from 'vue'

import { useWorkspace } from '@/app/useWorkspace'
import { platformById, usePlatforms } from '@/features/variants/api'
import { api, unwrap, type Schemas } from '@/shared/api/client'
import { formatDateTime } from '@/shared/lib/format'

import { auditDetails, type AuditEvent } from '../details'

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
/** Who an event came through: a member on the pages, or AI acting for them. */
type Source = Schemas['AuditSource']
const SOURCES: { value: Source | ''; label: string }[] = [
  { value: '', label: '全部来源' },
  { value: 'member', label: '成员在页面上' },
  { value: 'agent', label: '经 AI 助手' },
  { value: 'schedule', label: '经定时任务' },
  { value: 'mcp', label: '经 MCP' },
]
const PAGE = 50

const { workspaceId } = useWorkspace()
const group = ref<Group | ''>('')
const source = ref<Source | ''>('')
const page = ref(0)
watch([group, source], () => (page.value = 0))

const events = useQuery({
  queryKey: computed(() => ['audit', workspaceId.value, group.value, source.value, page.value]),
  queryFn: () =>
    unwrap(
      api.GET('/api/workspaces/{workspace_id}/audit', {
        params: {
          path: { workspace_id: workspaceId.value },
          query: {
            group: group.value || undefined,
            source: source.value || undefined,
            limit: PAGE,
            offset: page.value * PAGE,
          },
        },
      }),
    ),
  placeholderData: keepPreviousData,
})
const items = computed(() => events.data.value?.items ?? [])
const pages = computed(() => Math.ceil((events.data.value?.total ?? 0) / PAGE))

const platforms = usePlatforms(workspaceId)
const platformName = (id: string) => platformById(platforms.data.value, id)?.name ?? id
const details = (event: AuditEvent) => auditDetails(event, platformName)
</script>

<template>
  <NCard size="small">
    <div class="filters">
      <NRadioGroup v-model:value="group" size="small">
        <NRadioButton v-for="g in GROUPS" :key="g.key" :value="g.key">{{ g.label }}</NRadioButton>
      </NRadioGroup>
      <NSelect v-model:value="source" :options="SOURCES" size="small" class="source" aria-label="来源" data-testid="audit-source" />
    </div>
    <NSpin :show="events.isFetching.value && !events.data.value">
      <NEmpty v-if="events.isSuccess.value && !items.length" description="还没有记录" />
      <ol v-else class="events">
        <li v-for="e in items" :key="e.id" data-testid="audit-row">
          <time class="tp-muted">{{ formatDateTime(e.created_at) }}</time>
          <span class="actor">{{ e.actor_name }}</span>
          <NTag v-if="e.via_label" size="small" type="info" :bordered="false" data-testid="audit-via">经 {{ e.via_label }}</NTag>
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
.filters {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px 12px;
  margin-bottom: 12px;
}

.source {
  width: 160px;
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
