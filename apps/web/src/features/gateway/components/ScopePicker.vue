<script setup lang="ts">
import { computed } from 'vue'

import { reasonText } from '@/shared/i18n/reasons'
import { t } from '@/shared/i18n/text'
import Segmented from '@/shared/ui/Segmented.vue'
import { toastInfo } from '@/shared/ui/toast'

import type { Gateway } from '../api'
import { useGatewayActions } from '../useGatewayActions'

/** 谁能连: this computer, the same network, or everybody who reaches the server. */
const props = defineProps<{ gateway: Gateway; editable: boolean }>()
const actions = useGatewayActions()
const SCOPES = ['local', 'lan', 'server'] as const

/** The address in the network is known once it is open to it; the one on the internet has to be set first. */
function choose(value: Gateway['scope'] | null) {
  if (!value) return
  if (value === 'server' && !props.gateway.addresses.server) toastInfo(t('gateway.addressFirst'))
  else void actions.configure(props.gateway, { scope: value })
}
const scope = computed({ get: () => props.gateway.scope, set: choose })
</script>

<template>
  <div class="scope">
    <span class="tp-sub">{{ t('gateway.who') }}</span>
    <Segmented
      v-if="editable"
      v-model="scope"
      :label="t('gateway.who')"
      :options="SCOPES.map((value) => ({ value, label: t(`gateway.scope.${value}.name`) }))"
    />
    <b v-else class="tp-strong">{{ t(`gateway.scope.${gateway.scope}.name`) }}</b>
    <span v-if="gateway.problem" class="tp-sub tp-warn">{{ reasonText(gateway.problem) }}</span>
    <span v-else class="tp-sub">{{ t(`gateway.scope.${gateway.scope}.hint`) }}</span>
  </div>
</template>

<style scoped>
.scope {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px 14px;
  margin-top: 14px;
}
</style>
