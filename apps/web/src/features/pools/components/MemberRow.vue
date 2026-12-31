<script setup lang="ts">
import { useQueryClient } from '@tanstack/vue-query'
import { computed, ref } from 'vue'

import type { Account } from '@/features/accounts/api'
import { useAccountColors } from '@/features/accounts/colors'
import { expectedRemaining, isStaleQuota, mainWindows, metered, paceText, resetText, windowLabel, windowValue } from '@/features/accounts/quota'
import { useSignInFlow } from '@/features/accounts/signInFlow'
import { useVendors } from '@/features/accounts/vendors'
import { useGatewayApi, useGatewayModels } from '@/features/gateway/api'
import { useProxies } from '@/features/proxies/api'
import { useTokensToday } from '@/features/usage/today'
import { attempt } from '@/shared/api/attempt'
import { reasonText } from '@/shared/i18n/reasons'
import { listText, t } from '@/shared/i18n/text'
import { formatTokens } from '@/shared/lib/format'
import { elapsedText } from '@/shared/lib/time'
import ActionMenu, { type MenuAction } from '@/shared/ui/ActionMenu.vue'
import Flag from '@/shared/ui/Flag.vue'
import Icon from '@/shared/ui/Icon.vue'
import IconButton from '@/shared/ui/IconButton.vue'
import Meter from '@/shared/ui/Meter.vue'
import { RowOf } from '@/shared/ui/row'
import Tile from '@/shared/ui/Tile.vue'
import { toastDone, toastError } from '@/shared/ui/toast'
import UiButton from '@/shared/ui/UiButton.vue'

import type { Pool, PoolMember } from '../api'
import { usePoolActions } from '../usePoolActions'

/** One member: whether it is in use and why (not), what it has left, and its place in the order. */
const props = defineProps<{ pool: Pool; member: PoolMember; account?: Account; now: Date; editable: boolean }>()
const emit = defineEmits<{ grab: [event: PointerEvent]; step: [event: KeyboardEvent] }>()

const { vendorIcon } = useVendors()
const proxies = useProxies()
const signIn = useSignInFlow()
const actions = usePoolActions()
const gatewayApi = useGatewayApi()
const gatewayModels = useGatewayModels()
const queryClient = useQueryClient()
const hex = useAccountColors()
const probing = ref(false)

const probeModelName = computed(() => {
  if (props.pool.use !== 'gateway') return null
  const list = gatewayModels.data.value ?? []
  const offered = list.find(
    (m) => m.enabled && !m.name.endsWith('*') && m.order.some((step) => step.account_id === props.member.account_id),
  )
  return offered?.name ?? list.find((m) => m.enabled && !m.name.endsWith('*'))?.name ?? null
})

async function probeMember() {
  const model = probeModelName.value
  if (!model || probing.value) return
  probing.value = true
  const answer = await attempt(
    gatewayApi.testModel({ model, account_id: props.member.account_id }),
    t('common.failed'),
  )
  probing.value = false
  if (!answer) return
  const out = answer.value
  if (out.ok) {
    void queryClient.invalidateQueries({ queryKey: ['pools'] })
    void queryClient.invalidateQueries({ queryKey: ['accounts'] })
    toastDone(t('gateway.probeOk', { ms: elapsedText(out.latency_ms), account: out.account_name || props.account?.name || '' }))
  } else {
    toastError(reasonText(out.error) || out.detail || t('gateway.requestFailed', { status: out.status }))
  }
}

const login = computed(() => props.account?.logins.find((l) => l.account_id === props.member.account_id))
const quota = computed(() => ({ quota: login.value?.quota ?? null }))
const windows = computed(() => mainWindows(quota.value).slice(0, 2))
const byUse = computed(() => !!props.account && metered(props.account))
const today = useTokensToday(byUse)
const country = computed(() => {
  const proxy = props.account?.proxy_id ? proxies.byId.value.get(props.account.proxy_id) : undefined
  return (proxy?.pending_exit ?? proxy?.exit)?.country
})
const signedOut = computed(() => login.value?.status === 'needs_login')
const pinned = computed(() => props.pool.pinned_account_id === props.member.account_id)

const facts = computed(() =>
  [
    props.member.used_by.length ? t('pools.usedBy', { names: listText(props.member.used_by) }) : '',
    signedOut.value ? '' : resetText(windows.value.find((w) => w.resets_at), props.now),
    props.member.limit_five_hour === null ? '' : t('pools.ownLimit', { percent: props.member.limit_five_hour }),
    (props.member.weight ?? 1) > 1 ? t('pools.ownWeight', { weight: props.member.weight }) : '',
    props.member.max_concurrency ? t('pools.ownConcurrency', { limit: props.member.max_concurrency }) : '',
  ]
    .filter(Boolean)
    .join(' · '),
)
const active = computed(() => props.member.state === 'using' || props.member.state === 'next')
/** An API key has no quota to be read, so waiting for one is no reason. */
const why = computed(() => (byUse.value && props.member.reason?.code === 'quota_unknown' ? '' : reasonText(props.member.reason)))
const state = computed(() => (active.value ? t(`pools.state.${props.member.state}`) : why.value || t('pools.state.idle')))

const menu = computed<MenuAction[]>(() => {
  const { pool, member } = props
  return [
    ...(pool.use === 'gateway' && probeModelName.value
      ? [{ key: 'probe', icon: 'radar', label: t('pools.action.probe'), run: () => void probeMember() }]
      : []),
    {
      key: 'backup',
      icon: member.backup ? 'up' : 'down',
      label: t(member.backup ? 'pools.action.main' : 'pools.action.backup'),
      run: () => void actions.changeMember(pool, member, { backup: !member.backup }),
    },
    { key: 'limit', icon: 'sliders', label: t('pools.action.limit'), run: () => void actions.setLimit(pool, member, props.account?.name ?? '') },
    { key: 'weight', icon: 'order', label: t('pools.action.weight'), run: () => void actions.setWeight(pool, member, props.account?.name ?? '') },
    { key: 'concurrency', icon: 'gate', label: t('pools.action.concurrency'), run: () => void actions.setConcurrency(pool, member, props.account?.name ?? '') },
    {
      key: 'pause',
      icon: member.paused ? 'play' : 'pause',
      label: t(member.paused ? 'pools.action.resume' : 'pools.action.pause'),
      run: () => void actions.changeMember(pool, member, { paused: !member.paused }),
    },
    { key: 'remove', icon: 'x', label: t('pools.action.remove'), run: () => actions.removeMember(pool, member, props.account?.name ?? '') },
  ]
})

function signInAgain() {
  if (props.account && login.value) signIn.open({ kind: 'login', account: props.account, use: login.value.use })
}
</script>

<template>
  <div class="member" :class="{ using: member.used_by.length > 0, skipped: member.state === 'skipped' && !signedOut }">
    <button
      v-if="editable"
      type="button"
      class="grip"
      :aria-label="t('pools.move', { name: account?.name ?? '' })"
      @pointerdown="emit('grab', $event)"
      @keydown="emit('step', $event)"
    >
      <Icon name="grip" :size="16" />
    </button>
    <Tile :icon="account && vendorIcon(account.vendor_id)" class="fades" />
    <span class="who fades">
      <span class="name">
        <b class="tp-ellipsis">{{ account?.name ?? '…' }}</b>
        <Flag v-if="country" :country="country" size="xs" />
      </span>
      <span class="tp-sub tp-ellipsis">{{ facts || '—' }}</span>
    </span>
    <span v-if="byUse && account" class="by-use fades" :title="t('quota.meteredHint')"><span class="tp-sub">{{ t('quota.meteredToday') }}</span><b class="tp-number">{{ formatTokens(today(account) ?? 0) }}</b></span>
    <span v-else class="windows fades">
      <span v-for="window in windows" :key="window.kind" class="window" :title="[resetText(window, now), paceText(window, now)].filter(Boolean).join(' · ') || undefined">
        <span class="tp-sub">{{ windowLabel(login?.provider ?? '', window) }}</span>
        <Meter
          :value="window.remaining"
          :label="windowLabel(login?.provider ?? '', window, 'long')"
          :color="hex(account?.color)"
          :marker="expectedRemaining(window, now)"
          :stale="isStaleQuota(login?.quota)"
          :height="5"
        />
        <b class="tp-number">{{ windowValue(window) }}</b>
      </span>
    </span>
    <span class="state">
      <UiButton v-if="signedOut && editable" size="s" @click="signInAgain">{{ t('accounts.drawer.signIn') }}</UiButton>
      <span v-else :class="active ? ['active', member.state] : 'tp-sub'">{{ state }}</span>
    </span>
    <span v-if="editable" class="buttons">
      <RowOf :name="account?.name ?? ''">
        <IconButton
          v-if="pool.use === 'gateway' && probeModelName && member.state === 'skipped' && !signedOut"
          icon="radar"
          :loading="probing"
          :label="t('pools.action.probe')"
          @click="probeMember"
        />
        <IconButton
          icon="pin"
          :label="t(pinned ? 'pools.unpin' : 'pools.pin')"
          :pressed="pinned"
          @click="actions.pin(pool, pinned ? null : member.account_id, account?.name ?? '')"
        />
        <ActionMenu :actions="menu" :label="t('accounts.moreFor', { name: account?.name ?? '' })" />
      </RowOf>
    </span>
  </div>
</template>

<style scoped>
.member {
  display: grid;
  grid-template-columns: 22px auto minmax(0, 1.4fr) minmax(150px, 1fr) minmax(84px, auto) auto;
  gap: 12px;
  align-items: center;
  min-height: 58px;
  padding: calc(var(--tp-row-gap) * 0.7) 8px;
  border-radius: var(--tp-radius);
  background: var(--tp-surface);
}

.using {
  --tp-inset: var(--tp-surface);

  background: var(--tp-soft);
}

.skipped .fades {
  opacity: 0.5;
}

.grip {
  display: grid;
  place-items: center;
  height: 34px;
  color: var(--tp-text-faint);
  cursor: grab;
  touch-action: none;
}

.grip:active {
  cursor: grabbing;
}

.who {
  display: grid;
  min-width: 0;
}

.name {
  display: flex;
  align-items: center;
  gap: 7px;
  min-width: 0;
}

.name b {
  font-weight: 600;
}

.windows {
  display: grid;
  gap: 4px;
}

.by-use {
  display: flex;
  justify-content: space-between;
  gap: 8px;
  font-size: 12px;
}

.by-use b {
  font-weight: 500;
}

.window {
  display: grid;
  grid-template-columns: 34px 1fr 42px;
  gap: 8px;
  align-items: center;
  font-size: 12px;
}

.window b {
  font-weight: 500;
  text-align: right;
}

.state {
  font-size: 12.5px;
}

.active {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  font-weight: 600;
}

.active::before {
  width: 7px;
  height: 7px;
  border-radius: 50%;
  background: var(--tp-secondary);
  content: '';
}

.active.using::before {
  background: var(--tp-primary);
}

.buttons {
  display: flex;
}

@container page (max-width: 58rem) {
  .member {
    grid-template-columns: 22px auto minmax(0, 1fr) auto auto;
  }

  .windows {
    display: none;
  }
}

@media (max-width: 760px) {
  .member {
    grid-template-columns: 22px auto minmax(0, 1fr) auto auto;
  }

  .windows {
    display: none;
  }
}
</style>
