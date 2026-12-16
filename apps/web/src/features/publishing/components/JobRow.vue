<script setup lang="ts">
import { NTag } from 'naive-ui'
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'

import { assetUrl } from '@/features/media/api'
import PlatformBadge from '@/features/variants/components/PlatformBadge.vue'
import { formatDateTime, formatTime } from '@/shared/lib/format'

import { STATUS_TONE, type Job } from '../api'

/** One job in a list: what, where, when, and why it waits or stopped. */
const props = defineProps<{ job: Job; workspaceId: string; platformName: string; platformShort: string }>()
defineEmits<{ open: [] }>()
const { t } = useI18n()

const when = computed(() => {
  const j = props.job
  if (j.status === 'scheduled' && j.scheduled_at) return `计划 ${formatDateTime(j.scheduled_at)}`
  if (j.finished_at) return formatTime(j.finished_at)
  return `${formatTime(j.created_at)}加入`
})
const note = computed(() => props.job.waiting ?? (props.job.status === 'succeeded' ? '' : props.job.message))
</script>

<template>
  <button type="button" class="row" data-testid="job-row" :data-status="job.status" @click="$emit('open')">
    <span class="thumb">
      <img v-if="job.thumbnail_asset_id" :src="assetUrl(workspaceId, job.thumbnail_asset_id)" alt="" loading="lazy" />
    </span>
    <span class="main">
      <span class="line">
        <strong class="title">{{ job.title || job.work_title || '无标题' }}</strong>
        <NTag :type="STATUS_TONE[job.status]" size="small" round>{{ job.status_label }}</NTag>
        <NTag v-if="job.mode === 'semi' && job.status !== 'awaiting_confirmation'" size="small" round :bordered="false" data-testid="job-semi">
          半自动
        </NTag>
        <NTag v-if="job.reason === 'page_changed'" type="error" size="small" round :bordered="false" data-testid="job-page-changed">
          {{ t('publishing.reason.page_changed', { step: job.reason_step ?? '' }) }}
        </NTag>
      </span>
      <span class="line tp-muted small">
        <PlatformBadge :short="platformShort" :name="`${platformName} · ${job.account_name}`" size="small" />
        <span class="when">{{ when }}</span>
      </span>
      <span v-if="note" class="note small" :class="{ warn: job.status === 'awaiting_confirmation', error: job.status === 'failed' }">
        {{ note }}
      </span>
    </span>
  </button>
</template>

<style scoped>
.row {
  display: flex;
  gap: 12px;
  width: 100%;
  padding: 10px 12px;
  border: 1px solid var(--tp-border);
  border-radius: var(--tp-radius);
  background: var(--tp-surface);
  color: inherit;
  font: inherit;
  text-align: left;
  cursor: pointer;
}

.row:hover {
  border-color: var(--tp-primary);
}

.thumb {
  flex: none;
  width: 48px;
  height: 64px;
  overflow: hidden;
  border-radius: var(--tp-radius);
  background: var(--tp-page);
}

.thumb img {
  width: 100%;
  height: 100%;
  object-fit: cover;
}

.main {
  display: grid;
  gap: 4px;
  min-width: 0;
  flex: 1;
}

.line {
  display: flex;
  align-items: center;
  gap: 8px;
  min-width: 0;
}

.title {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.when {
  margin-left: auto;
  white-space: nowrap;
}

.small {
  font-size: 12px;
}

.note {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  color: var(--tp-text-muted);
}

.note.warn {
  color: var(--tp-warning);
}

.note.error {
  color: var(--tp-error);
}
</style>
