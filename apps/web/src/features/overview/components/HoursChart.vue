<script setup lang="ts">
import { computed } from 'vue'

import { t } from '@/shared/i18n/text'
import { formatTokens } from '@/shared/lib/format'

import { busiest, type Hour } from '../statistics'

/** Tokens in each hour of today. The hour that runs now has the colour of "now". */
const props = defineProps<{ hours: readonly Hour[] }>()
const emit = defineEmits<{ hover: [hour: Hour | null] }>()

const label = computed(() => {
  const most = busiest(props.hours)
  return most ? t('overview.hours.most', { hour: most.hour, tokens: formatTokens(most.tokens) }) : t('overview.hours.none')
})
const titleOf = ({ hour, tokens, state }: Hour) =>
  t(state === 'ahead' ? 'overview.hours.ahead' : 'overview.hours.of', { hour, tokens: formatTokens(tokens) })
</script>

<template>
  <div class="bars" role="img" :aria-label="label" @pointerleave="emit('hover', null)">
    <span
      v-for="hour in hours"
      :key="hour.hour"
      :title="titleOf(hour)"
      @pointerenter="emit('hover', hour)"
    >
      <i :class="hour.state" :style="{ height: `${hour.height}%` }" />
    </span>
  </div>
  <div class="scale tp-sub tp-number" aria-hidden="true"><span v-for="hour in [0, 6, 12, 18, 24]" :key="hour">{{ hour ? hour : t('overview.hours.start') }}</span></div>
</template>

<style scoped>
.bars {
  display: flex;
  align-items: stretch;
  flex: 1;
  min-height: 64px;
  border-bottom: 1px solid var(--tp-border);
}

.bars span {
  display: flex;
  flex: 1;
  align-items: flex-end;
  padding: 0 1.5px;
}

i {
  width: 100%;
  border-radius: 3px 3px 0 0;
  background: color-mix(in oklab, var(--tp-text-muted) 38%, var(--tp-surface));
  transition:
    height 0.6s var(--tp-spring),
    background-color 0.16s;
}

.now {
  background: var(--tp-secondary);
}

span:hover > i {
  background: var(--tp-text);
}

.scale {
  display: flex;
  justify-content: space-between;
  margin-top: 5px;
  font-size: 11.5px;
}
</style>
