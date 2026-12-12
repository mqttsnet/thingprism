<script setup lang="ts">
import { computed } from 'vue'

import { formatCount, NOT_CONNECTED, sourceLabel, type MetricSum } from '../metrics'

/** One metric over one or more posts: the number, or 未接入 when no post has a value from a
 * trusted source. The exact value, the sample size and the source are in the tooltip, and under
 * the number when ``source`` is set. */
const props = defineProps<{ sum?: MetricSum | null; source?: boolean }>()

const shown = computed(() => (props.sum && props.sum.value !== null ? { ...props.sum, value: props.sum.value } : null))
const label = computed(() => (shown.value ? sourceLabel(shown.value.sources, shown.value.latest_at) : NOT_CONNECTED))
const title = computed(() =>
  shown.value
    ? `${shown.value.value.toLocaleString('zh-CN')} · ${shown.value.posts} 条帖子有数据 · ${label.value}`
    : '没有来自官方接口、导入或手填的数据',
)
</script>

<template>
  <span class="metric" :title="title">
    <template v-if="shown">
      <span class="value" data-testid="metric-value">{{ formatCount(shown.value) }}</span>
      <span v-if="source" class="source" data-testid="metric-source">{{ label }}</span>
    </template>
    <span v-else class="missing" data-testid="metric-missing">{{ NOT_CONNECTED }}</span>
  </span>
</template>

<style scoped>
.metric {
  display: inline-grid;
  justify-items: end;
  font-variant-numeric: tabular-nums;
}

.source {
  color: var(--tp-text-muted);
  font-size: 11px;
  white-space: nowrap;
}

.missing {
  color: var(--tp-text-muted);
  font-size: 12px;
  white-space: nowrap;
}
</style>
