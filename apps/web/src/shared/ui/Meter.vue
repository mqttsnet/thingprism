<script setup lang="ts">
import './bar.css'

import { computed } from 'vue'

import { t } from '../i18n/text'
import { rem } from '../lib/rem'

/**
 * How much is left, 0 to 100: the one bar for it (./bar.css). `null` is unknown: an empty hatched track that says
 * so, never a full or an empty bar. `edge` squares the left end, where the prism's ray runs into it.
 */
const props = withDefaults(
  defineProps<{
    value: number | null | undefined
    label: string
    /** What a screen reader says in place of the percentage. */
    text?: string
    /** Left out: the colour its surroundings give it (`--tp-bar-color`), else that of text. */
    color?: string
    /** Left out: the height its surroundings give it (`--tp-bar-height`), else 6. */
    height?: number
    edge?: boolean
    /** Even-use pace guide position (0..100). */
    marker?: number | null
    /** Reading is stale or last refresh failed: dim and desaturate so it is not mistaken for fresh data. */
    stale?: boolean
  }>(),
  { text: undefined, color: undefined, height: undefined, marker: null, stale: false },
)

const known = computed(() => typeof props.value === 'number')
/** A meter must have a value; without one it is a picture of not knowing. */
const spoken = computed(() =>
  known.value
    ? { role: 'meter', 'aria-label': props.label, 'aria-valuemin': 0, 'aria-valuemax': 100, 'aria-valuenow': props.value!, 'aria-valuetext': props.text ?? `${props.value}%` }
    : { role: 'img', 'aria-label': `${props.label}: ${t('common.unknown')}` },
)
const width = computed(() => `${Math.min(100, Math.max(0, props.value ?? 0))}%`)
const markerLeft = computed(() => (typeof props.marker === 'number' && props.marker > 2 && props.marker < 98 ? `${props.marker}%` : null))
const own = computed(() => ({
  ...(props.color ? { '--tp-bar-color': props.color } : {}),
  ...(props.height ? { '--tp-bar-height': rem(props.height) } : {}),
}))
</script>

<template>
  <span class="tp-bar" :class="{ edge, unknown: !known, stale }" v-bind="spoken" :style="own">
    <i v-if="known" :style="{ width }" />
    <u v-if="known && markerLeft" :style="{ left: markerLeft }" aria-hidden="true" />
  </span>
</template>
