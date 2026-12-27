<script setup lang="ts">
import { NQrCode } from 'naive-ui'

import { PAPER } from '@/app/theme'

/** Something for a phone's camera. Always dark on light: many cameras do not read it the other way. */
withDefaults(defineProps<{ value: string; label: string; size?: number }>(), { size: 180 })
</script>

<template>
  <span class="code" role="img" :aria-label="label"><NQrCode :value="value" :size="size" :padding="0" :color="PAPER.ink" :background-color="PAPER.light" /></span>
</template>

<style scoped>
.code {
  display: inline-block;
  padding: 10px;
  border-radius: var(--tp-radius);
  background: v-bind('PAPER.light');
  line-height: 0;
}
</style>
