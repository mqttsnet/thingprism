<script setup lang="ts">
import { computed } from 'vue'

import { leftText } from '@/features/accounts/quota'
import { stateText } from '@/features/accounts/state'
import { useVendors } from '@/features/accounts/vendors'
import { t } from '@/shared/i18n/text'
import IconButton from '@/shared/ui/IconButton.vue'
import Meter from '@/shared/ui/Meter.vue'

import type { Band } from '../bands'

/** One ray of the spectrum, become a bar: whose it is, how much is left, and the way to start it. */
const props = defineProps<{ band: Band; color: string }>()
const emit = defineEmits<{ open: []; act: [] }>()

const { vendorLabel } = useVendors()

const name = computed(() => (props.band.kind === 'pool' ? props.band.pool.name : props.band.account.name))
const detail = computed(() =>
  props.band.kind === 'pool'
    ? t('overview.poolSize', { count: props.band.pool.members.length })
    : vendorLabel(props.band.account.vendor_id),
)
const trouble = computed(() => props.band.kind === 'account' && !['ok', 'low'].includes(props.band.state.code))
const status = computed(() => {
  const { band } = props
  if (band.kind === 'pool') return band.remaining === null ? t('overview.poolUnknown') : t('overview.poolLeft', { percent: band.remaining })
  return trouble.value ? stateText(band.state, band.account) : leftText(band.account)
})
const warn = computed(() => props.band.kind === 'account' && props.band.state.tone === 'warn')

const action = computed(() => {
  const code = props.band.kind === 'account' ? props.band.state.code : 'ok'
  if (code === 'needs_login') return { icon: 'key', label: t('overview.signInAgain', { name: name.value }) }
  if (code === 'proxy_down' || code === 'exit_changed') return { icon: 'globe', label: t('overview.changeProxy', { name: name.value }) }
  return { icon: 'play', label: t('overview.start', { name: name.value }) }
})
</script>

<template>
  <li class="band">
    <button type="button" class="open" @click="emit('open')">
      <span class="words">
        <b class="tp-ellipsis">{{ name }}</b>
        <span class="tp-sub tp-ellipsis detail">{{ detail }}</span>
        <span class="tp-sub tp-number status" :class="{ 'tp-warn': warn }">{{ status }}</span>
      </span>
      <Meter :value="band.dim ? (band.remaining ?? 0) : band.remaining" :label="t('overview.left', { name })" :color="color" :height="12" edge />
    </button>
    <IconButton :icon="action.icon" :label="action.label" accent class="go" @click="emit('act')" />
  </li>
</template>

<style scoped>
.band {
  display: grid;
  grid-template-columns: minmax(0, 1fr) 36px;
  align-items: end;
  gap: 16px;
  height: 62px;
  padding-bottom: 13px;
}

.open {
  display: block;
  width: 100%;
  min-width: 0;
}

.words {
  display: flex;
  align-items: baseline;
  gap: 7px;
  height: 22px;
  margin-bottom: 6px;
}

b {
  font-weight: 600;
}

.detail {
  flex: 0 1 auto;
}

.status {
  flex: none;
  margin-left: auto;
}

.open:hover b {
  text-decoration: underline;
  text-decoration-color: var(--tp-text-faint);
  text-underline-offset: 3px;
}

.go {
  margin-bottom: -11px;
  border-radius: 50%;
}

@media (max-width: 760px) {
  .band {
    gap: 6px;
  }

  .detail {
    display: none;
  }
}
</style>
