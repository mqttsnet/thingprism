<script setup lang="ts">
import { computed } from 'vue'

import { t } from '../i18n/text'
import { rem } from '../lib/rem'

/**
 * How much is left, 0 to 100. `null` is unknown: an empty hatched track that says so, never a full or
 * an empty bar. `edge` squares the left end, where the prism's ray runs into it.
 */
const props = withDefaults(
  defineProps<{ value: number | null | undefined; label: string; color?: string; height?: number; edge?: boolean }>(),
  { color: 'var(--tp-text)', height: 6 },
)

const known = computed(() => typeof props.value === 'number')
/** A meter must have a value; without one it is a picture of not knowing. */
const spoken = computed(() =>
  known.value
    ? { role: 'meter', 'aria-label': props.label, 'aria-valuemin': 0, 'aria-valuemax': 100, 'aria-valuenow': props.value!, 'aria-valuetext': `${props.value}%` }
    : { role: 'img', 'aria-label': `${props.label}: ${t('common.unknown')}` },
)
const width = computed(() => `${Math.min(100, Math.max(0, props.value ?? 0))}%`)
</script>

<template>
  <span
    class="meter"
    :class="{ edge, unknown: !known }"
    v-bind="spoken"
    :style="{ '--height': rem(height), '--color': color }"
  >
    <i :style="{ width }" />
  </span>
</template>

<style scoped>
.meter {
  display: block;
  overflow: hidden;
  height: var(--height);
  border-radius: var(--tp-radius-s);
  background: var(--tp-track);
}

.edge {
  border-radius: 0 var(--tp-radius-s) var(--tp-radius-s) 0;
}

.unknown {
  background: repeating-linear-gradient(135deg, var(--tp-track) 0 5px, transparent 5px 9px);
}

i {
  display: block;
  height: 100%;
  border-radius: inherit;
  background: var(--color);
  transform-origin: 0 50%;
  transition:
    width 0.55s var(--tp-spring),
    background-color 0.25s;
}
</style>
