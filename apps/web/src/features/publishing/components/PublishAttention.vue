<script setup lang="ts">
import { NButton, NEmpty, NSkeleton, NTag } from 'naive-ui'
import { computed } from 'vue'

import { useWorkspace } from '@/app/useWorkspace'
import { formatDateTime, formatTime } from '@/shared/lib/format'

import { STATUS_TONE, useJobs, useSummary } from '../api'

/** Home panel: publishes that need a person, then the next scheduled ones. */
const { workspaceId } = useWorkspace()
const summary = useSummary(workspaceId)
const attention = useJobs(workspaceId, { view: 'attention', limit: 5 })
const upcoming = useJobs(workspaceId, { view: 'active', order: 'upcoming', limit: 5 })
const items = computed(() => {
  const first = attention.data.value?.items ?? []
  return [...first, ...(upcoming.data.value?.items ?? [])].slice(0, 5)
})
const loading = computed(() => attention.isPending.value || upcoming.isPending.value)
</script>

<template>
  <div data-testid="publish-attention">
    <NSkeleton v-if="loading" text :repeat="3" />
    <NEmpty v-else-if="!items.length" size="small" description="没有排队或需要处理的发布">
      <template #extra>
        <span class="tp-muted small">今天已发布 {{ summary.data.value?.today_succeeded ?? 0 }} 条</span>
      </template>
    </NEmpty>
    <ul v-else class="list">
      <li v-for="job in items" :key="job.id">
        <RouterLink :to="{ name: 'publish', params: { workspaceId }, query: { view: 'all', job: job.id } }" class="row">
          <NTag :type="STATUS_TONE[job.status]" size="small" round>{{ job.status_label }}</NTag>
          <span class="title">{{ job.title || job.work_title || '无标题' }}</span>
          <span class="tp-muted small">
            {{ job.account_name }} ·
            {{ job.status === 'scheduled' && job.scheduled_at ? formatDateTime(job.scheduled_at) : formatTime(job.finished_at ?? job.created_at) }}
          </span>
        </RouterLink>
      </li>
    </ul>
    <RouterLink v-if="(summary.data.value?.attention ?? 0) > 5" :to="{ name: 'publish', params: { workspaceId } }">
      <NButton size="small" quaternary>查看全部 {{ summary.data.value?.attention }} 条待处理</NButton>
    </RouterLink>
  </div>
</template>

<style scoped>
.list {
  display: grid;
  gap: 2px;
  margin: 0;
  padding: 0;
  list-style: none;
}

.row {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 6px 4px;
  border-radius: var(--tp-radius);
  color: inherit;
  font-size: 13px;
  text-decoration: none;
}

.row:hover {
  background: var(--tp-page);
}

.title {
  flex: 1;
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.small {
  font-size: 12px;
}
</style>
