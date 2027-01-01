<script setup lang="ts">
import { computed } from 'vue'

import { t } from '@/shared/i18n/text'
import StatusDot from '@/shared/ui/StatusDot.vue'

import type { Instance } from '../api'
import { isOpen, STATE_TONES, windowDetail, type Cut } from '../state'

/** Whether a window runs, for how long, and what is in its way when it does not. */
const props = defineProps<{ window: Instance; now: Date; cut?: Cut }>()

const held = computed(() => !!props.cut && isOpen(props.window))
const detail = computed(() => windowDetail(props.window, props.now, props.cut))
</script>

<template>
  <span class="state"><StatusDot :tone="held ? 'warn' : STATE_TONES[window.state]" />{{ t(`windows.state.${window.state}`) }}</span>
  <span class="tp-sub detail" :class="{ 'tp-warn': held }" :title="isOpen(window) && window.verified ? t('windows.verifiedHint') : undefined">{{ detail }}</span>
</template>

<style scoped>
.state {
  display: flex;
  align-items: center;
  gap: 7px;
  white-space: nowrap;
}

.detail {
  display: block;
  max-width: 240px;
  text-wrap: balance;
}
</style>
