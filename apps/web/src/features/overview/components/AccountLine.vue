<script setup lang="ts">
import { computed } from 'vue'

import { expectedRemaining, isStaleQuota, leadWindow, metered, resetText, windowValue } from '@/features/accounts/quota'
import { stateText, type StateContext } from '@/features/accounts/state'
import { useVendors } from '@/features/accounts/vendors'
import type { Proxy } from '@/features/proxies/api'
import { exitOf } from '@/features/proxies/state'
import { placeText } from '@/features/proxies/texts'
import { useWorkspaceId } from '@/shared/api/workspace'
import { listText, t } from '@/shared/i18n/text'
import { formatTokens } from '@/shared/lib/format'
import Flag from '@/shared/ui/Flag.vue'
import Icon from '@/shared/ui/Icon.vue'
import { levelColor } from '@/shared/ui/levels'
import Meter from '@/shared/ui/Meter.vue'

import type { AccountRow } from '../rows'
import RowFrame from './RowFrame.vue'

/** An account: its way out, who uses it, and what is left of it in its own colour. */
const props = defineProps<{ row: AccountRow; color: string; proxy: Proxy | undefined; context: StateContext; /** Tokens since midnight. */ today: number | undefined }>()
const emit = defineEmits<{ act: [] }>()

const workspaceId = useWorkspaceId()
const { vendorIcon, vendorById } = useVendors()
const account = computed(() => props.row.account)
const lead = computed(() => leadWindow(account.value))
const code = computed(() => props.row.state.code)

const detail = computed(() => {
  if (props.row.stuck || code.value === 'cooldown') return stateText(props.row.state, account.value)
  if (props.row.users.length) return listText(props.row.users)
  if (code.value === 'low' || code.value === 'used_up') return resetText(lead.value, props.context.now) || stateText(props.row.state, account.value)
  return code.value === 'unknown' ? stateText(props.row.state, account.value) : t('overview.ready')
})
const warn = computed(() => props.row.stuck || (!props.row.users.length && (code.value === 'low' || code.value === 'used_up')))
const meter = computed(() => {
  if (props.row.stuck) return 'var(--tp-text-faint)'
  return levelColor(props.row.remaining, { low: props.context.lowPercent, fine: `color-mix(in oklab, ${props.color} 82%, var(--tp-text))` })
})
const byUse = computed(() => metered(account.value))
const value = computed(() => {
  if (code.value === 'needs_login' || code.value === 'inside') return '—'
  return byUse.value ? (props.today === undefined ? '' : formatTokens(props.today)) : windowValue(lead.value)
})
const exit = computed(() => (props.proxy ? exitOf(props.proxy) : null))

const action = computed(() => {
  const { name } = account.value
  if (code.value === 'needs_login') return { icon: 'key', label: t('overview.signInAgain', { name }) }
  if (props.row.stuck) return { icon: 'globe', label: t('overview.changeProxy', { name }) }
  const vendor = vendorById.value.get(account.value.vendor_id)
  if (vendor?.work) return { icon: 'play', label: t('overview.start', { name }) }
  if (vendor?.chat || account.value.logins.some((l) => l.use === 'chat')) return { icon: 'chat', label: t('overview.openChat', { name }) }
  return undefined
})
</script>

<template>
  <RowFrame
    :flow="row.key"
    :to="{ name: 'accounts', params: { workspaceId }, query: { id: account.id } }"
    :name="account.name"
    :value="value"
    :stuck="row.stuck"
    :quiet="code === 'cooldown'"
    :action="action"
    @act="emit('act')"
  >
    <template #sign>
      <span v-if="proxy" :title="t('overview.exit', { place: placeText(exit) || proxy.name })"><Flag :country="exit?.country" /></span>
      <i v-else class="direct" :title="t(account.proxy_id ? 'accounts.proxyNotShared' : 'accounts.direct')" />
    </template>
    <template #icon><Icon :name="vendorIcon(account.vendor_id)" :size="16" /></template>
    <span :class="{ 'tp-warn': warn }">{{ detail }}</span>
    <template #meter>
      <span v-if="byUse" class="tp-sub by-use" :title="t('quota.meteredHint')">{{ t('quota.meteredToday') }}</span>
      <Meter
        v-else-if="code !== 'inside'"
        :value="row.stuck ? 0 : row.remaining"
        :label="t('overview.left', { name: account.name })"
        :color="meter"
        :marker="row.stuck ? null : expectedRemaining(lead, context.now)"
        :stale="isStaleQuota(account.quota)"
        :height="5"
      />
    </template>
  </RowFrame>
</template>

<style scoped>
.by-use {
  font-size: 12px;
  text-align: right;
}

.direct {
  width: 5px;
  height: 5px;
  border-radius: 50%;
  background: var(--tp-text-faint);
}
</style>
