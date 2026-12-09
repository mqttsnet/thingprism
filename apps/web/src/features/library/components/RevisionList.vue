<script setup lang="ts">
import { NEmpty, NTag } from 'naive-ui'

import { formatTime } from '@/shared/lib/format'

import { REASON_LABELS, type RevisionSummary } from '../api'

/** Revisions, newest first. Clicking one opens it. */
defineProps<{ revisions: RevisionSummary[]; currentId?: string | null }>()
const emit = defineEmits<{ open: [string] }>()

const REASON_TYPES: Partial<Record<RevisionSummary['reason'], 'warning' | 'info' | 'primary'>> = {
  conflict: 'warning',
  restore: 'info',
  ai_accept: 'primary',
  publish: 'info',
}
</script>

<template>
  <NEmpty v-if="!revisions.length" description="还没有保存过修订" size="small" />
  <ol v-else class="revisions">
    <li v-for="revision in revisions" :key="revision.id">
      <button type="button" class="revision" :data-revision="revision.number" @click="emit('open', revision.id)">
        <span class="number">#{{ revision.number }}</span>
        <span class="info">
          <span class="title">{{ revision.title || '未命名作品' }}</span>
          <span class="tp-muted when">
            {{ formatTime(revision.created_at) }}<template v-if="revision.created_by_name"> · {{ revision.created_by_name }}</template>
          </span>
        </span>
        <NTag size="small" :bordered="false" :type="REASON_TYPES[revision.reason] ?? 'default'">
          {{ REASON_LABELS[revision.reason] }}
        </NTag>
        <NTag v-if="revision.id === currentId" size="small" :bordered="false" type="success">当前</NTag>
      </button>
    </li>
  </ol>
</template>

<style scoped>
.revisions {
  display: grid;
  gap: 4px;
  margin: 0;
  padding: 0;
  list-style: none;
}

.revision {
  display: flex;
  align-items: center;
  gap: 10px;
  width: 100%;
  padding: 8px 10px;
  border: 0;
  border-radius: var(--tp-radius);
  background: none;
  color: inherit;
  text-align: left;
  cursor: pointer;
}

.revision:hover,
.revision:focus-visible {
  background: var(--tp-secondary-soft);
  outline: none;
}

.number {
  min-width: 32px;
  font-weight: 700;
  color: var(--tp-secondary);
}

.info {
  display: grid;
  flex: 1;
  min-width: 0;
}

.title {
  overflow: hidden;
  white-space: nowrap;
  text-overflow: ellipsis;
}

.when {
  font-size: 12px;
}
</style>
