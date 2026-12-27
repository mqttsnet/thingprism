<script setup lang="ts">
import { computed } from 'vue'

import { t } from '../i18n/text'

/** Latency of the last checks, one bar each, newest on the right. 0 is a check that failed. */
const props = withDefaults(defineProps<{ values: readonly number[]; count?: number; large?: boolean }>(), { count: 16 })

const SLOW_MS = 250
/** Bars reach the top at this latency. */
const FULL_MS = 220

const bars = computed(() =>
  props.values.slice(-props.count).map((ms) => ({
    state: ms === 0 ? 'failed' : ms > SLOW_MS ? 'slow' : 'fine',
    height: ms === 0 ? 100 : Math.max(16, Math.min(100, (ms / FULL_MS) * 100)),
  })),
)
const summary = computed(() => {
  const failed = bars.value.filter((b) => b.state === 'failed').length
  const total = bars.value.length
  if (total === 0) return t('ui.checksNone')
  return failed ? t('ui.checksFailed', { total, failed }) : t('ui.checksFine', { count: total })
})
</script>

<template>
  <span class="history" :class="{ large }" role="img" :aria-label="summary" :title="summary">
    <i v-for="(bar, i) in bars" :key="i" :class="bar.state" :style="{ height: `${bar.height}%` }" />
  </span>
</template>

<style scoped>
.history {
  display: flex;
  align-items: flex-end;
  gap: 2px;
  height: 14px;
}

i {
  width: 3px;
  border-radius: 1.5px;
  background: var(--tp-success);
  opacity: 0.55;
  transition: height var(--tp-spring-time) var(--tp-spring);
}

.slow {
  background: var(--tp-warning-fill);
}

.failed {
  background: var(--tp-warning);
  opacity: 0.35;
}

i:last-child {
  opacity: 1;
}

.large {
  gap: 3px;
  height: 52px;
}

.large i {
  flex: 1;
  width: auto;
  border-radius: var(--tp-radius-xs);
}
</style>
