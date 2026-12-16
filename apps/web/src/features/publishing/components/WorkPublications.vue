<script setup lang="ts">
import { IconSend } from '@tabler/icons-vue'
import { NButton, NCard, NTag } from 'naive-ui'
import { computed, ref } from 'vue'
import { useI18n } from 'vue-i18n'

import { useWorkspace } from '@/app/useWorkspace'
import { platformById, usePlatforms } from '@/features/variants/api'
import PlatformBadge from '@/features/variants/components/PlatformBadge.vue'
import { formatTime } from '@/shared/lib/format'

import { STATUS_TONE, useJobs } from '../api'
import JobDrawer from './JobDrawer.vue'
import PublishDialog from './PublishDialog.vue'

/** Where a work has been published, and a way to publish its platform versions. */
const props = defineProps<{ workspaceId: string; workId: string; variantIds: string[] }>()
const { can } = useWorkspace()
const { t } = useI18n()
const platforms = usePlatforms(() => props.workspaceId)
const jobs = useJobs(
  () => props.workspaceId,
  computed(() => ({ view: 'all' as const, workId: props.workId, limit: 20 })),
)
const items = computed(() => jobs.data.value?.items ?? [])
const opened = ref<string | null>(null)
const publishing = ref(false)
</script>

<template>
  <NCard title="发布记录" data-testid="work-publications">
    <template v-if="can('operator') && variantIds.length" #header-extra>
      <NButton size="small" secondary @click="publishing = true">
        <template #icon><IconSend :size="16" /></template>
        发布
      </NButton>
    </template>
    <p v-if="!items.length" class="tp-muted small">
      {{ variantIds.length ? '还没有发布过。在平台稿里点「发布」，选择账号和时间。' : '先新建平台稿，再发布到对应平台的账号。' }}
    </p>
    <ul v-else class="list">
      <li v-for="job in items" :key="job.id">
        <button type="button" class="row" @click="opened = job.id">
          <PlatformBadge :short="platformById(platforms.data.value, job.platform)?.short ?? '?'" size="small" />
          <span class="account">{{ job.account_name }}</span>
          <span class="tp-muted small">{{ formatTime(job.scheduled_at ?? job.finished_at ?? job.created_at) }}</span>
          <NTag v-if="job.reason === 'page_changed'" type="error" size="small" round :bordered="false" data-testid="job-page-changed">
            {{ t('publishing.reason.page_changed', { step: job.reason_step ?? '' }) }}
          </NTag>
          <NTag :type="STATUS_TONE[job.status]" size="small" round>{{ job.status_label }}</NTag>
        </button>
      </li>
    </ul>
    <RouterLink v-if="(jobs.data.value?.total ?? 0) > items.length" :to="{ name: 'publish', params: { workspaceId }, query: { view: 'all' } }" class="more small">
      查看全部
    </RouterLink>
  </NCard>

  <JobDrawer :job-id="opened" @close="opened = null" />
  <PublishDialog v-model:show="publishing" :workspace-id="workspaceId" :variant-ids="variantIds" />
</template>

<style scoped>
.small {
  font-size: 12px;
}

.list {
  display: grid;
  gap: 4px;
  margin: 0;
  padding: 0;
  list-style: none;
}

.row {
  display: flex;
  align-items: center;
  gap: 8px;
  width: 100%;
  padding: 6px 4px;
  border: 0;
  border-radius: var(--tp-radius);
  background: none;
  color: inherit;
  font: inherit;
  font-size: 13px;
  text-align: left;
  cursor: pointer;
}

.row:hover {
  background: var(--tp-page);
}

.account {
  flex: 1;
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.more {
  display: inline-block;
  margin-top: 8px;
}
</style>
