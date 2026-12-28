<script setup lang="ts">
import { computed } from 'vue'

import { reasonText } from '@/shared/i18n/reasons'
import { t } from '@/shared/i18n/text'
import { durationText, sinceText } from '@/shared/lib/time'
import StatusDot from '@/shared/ui/StatusDot.vue'

import type { Instance } from '../api'
import { isOpen, STATE_TONES } from '../state'

/** Whether a window runs, for how long, and what is in its way when it does not. */
const props = defineProps<{ window: Instance; now: Date; cut?: 'down' | 'changed' }>()

const held = computed(() => !!props.cut && isOpen(props.window))
const detail = computed(() => {
  const { window: w, now } = props
  if (w.state_reason) return reasonText(w.state_reason)
  if (held.value) return t(props.cut === 'down' ? 'accountState.proxy_down' : 'accountState.exit_changed')
  if (isOpen(w)) {
    return [w.started_at && durationText(w.started_at, now), w.verified && t('windows.verified')].filter(Boolean).join(' · ')
  }
  if (w.state !== 'stopped') return ''
  return w.last_used_at ? t('windows.usedAt', { when: sinceText(w.last_used_at, now) }) : t('windows.neverStarted')
})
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
