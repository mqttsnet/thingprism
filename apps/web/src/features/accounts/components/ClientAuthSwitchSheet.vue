<script setup lang="ts">
import { computed, ref, watch } from 'vue'

import { usePreferences } from '@/app/preferences'
import { useInstanceApi, useInstances } from '@/features/instances/api'
import { isLive } from '@/features/instances/state'
import { useLaunch } from '@/features/instances/useLaunch'
import { attempt } from '@/shared/api/attempt'
import { t } from '@/shared/i18n/text'
import EmptyState from '@/shared/ui/EmptyState.vue'
import { RowOf } from '@/shared/ui/row'
import Sheet from '@/shared/ui/Sheet.vue'
import StatusDot, { type Tone } from '@/shared/ui/StatusDot.vue'
import Tile from '@/shared/ui/Tile.vue'
import { toastDone } from '@/shared/ui/toast'
import UiButton from '@/shared/ui/UiButton.vue'

import { useAccountApi, useAccounts } from '../api'
import { clientEntriesFor, type ClientAuthEntry } from '../clientAuth'
import { useSignInFlow } from '../signInFlow'
import { accountHint } from '../state'
import { useAccountRights } from '../useAccountRights'
import { useVendors, type Provider } from '../vendors'

/** Unified authorized-account manager & 1-click switcher for an AI client product. */
const props = defineProps<{
  provider: Provider | null
  deviceId?: string | null
}>()
const open = defineModel<boolean>('open', { required: true })

const preferences = usePreferences()
const accounts = useAccounts()
const accountApi = useAccountApi()
const instances = useInstances()
const instanceApi = useInstanceApi()
const { launchAccount } = useLaunch()
const signIn = useSignInFlow()
const rights = useAccountRights()
const { providerIcon } = useVendors()

const syncLiveWindows = ref(true)
const busyId = ref<string | null>(null)

const entries = computed(() => (props.provider ? clientEntriesFor(props.provider.id, accounts.data.value ?? []) : []))
const readyCount = computed(() => entries.value.filter((e) => e.ready).length)
const liveWindows = computed(() => {
  if (!props.provider) return []
  return (instances.data.value ?? []).filter(
    (w) => w.provider === props.provider!.id && isLive(w) && (!props.deviceId || w.device_id === props.deviceId),
  )
})

watch(
  () => [open.value, props.provider?.id] as const,
  ([isOpen]) => {
    if (isOpen) syncLiveWindows.value = true
  },
)

function toneOf(entry: ClientAuthEntry): Tone {
  if (entry.paused) return 'off'
  if (entry.needsLogin) return 'error'
  if (entry.remainingPercent !== null && entry.remainingPercent <= 10) return 'warn'
  return 'ok'
}

function stateLabel(entry: ClientAuthEntry): string {
  if (entry.paused) return t('accountState.paused')
  if (entry.needsLogin) return t('accountState.needs_login')
  if (entry.remainingPercent !== null) return t('quota.left', { percent: entry.remainingPercent })
  return t('accountState.ok')
}

async function activate(entry: ClientAuthEntry) {
  if (!props.provider || busyId.value) return
  busyId.value = entry.loginAccountId
  try {
    const ok = await attempt(accountApi.makeDefault(entry.loginAccountId), t('common.failed'))
    if (!ok) return
    let switchedWindows = 0
    if (syncLiveWindows.value && liveWindows.value.length > 0) {
      for (const win of liveWindows.value) {
        if (win.account_id === entry.loginAccountId) continue
        const moved = await attempt(
          instanceApi.switchTo(win.id, { account_id: entry.loginAccountId, keep_conversation: true }),
          t('common.failed'),
        )
        if (moved) switchedWindows += 1
      }
    }
    toastDone(
      switchedWindows > 0
        ? t('accounts.clientAuth.switchedWithWindows', {
            tool: props.provider.name,
            name: entry.account.name,
            count: switchedWindows,
          })
        : t('accounts.madeDefault', { tool: props.provider.name, name: entry.account.name }),
    )
  } finally {
    busyId.value = null
  }
}

async function launch(entry: ClientAuthEntry) {
  open.value = false
  await launchAccount(entry.account)
}

function reauthorize(entry: ClientAuthEntry) {
  open.value = false
  signIn.open({ kind: 'login', account: entry.account, use: 'work' })
}

function addAuthorized() {
  if (!props.provider) return
  const vendorId = props.provider.vendor_id
  open.value = false
  signIn.open({ kind: 'add', vendorId, use: 'work' })
}
</script>

<template>
  <Sheet
    v-model:open="open"
    :title="provider ? t('accounts.clientAuth.sheetTitle', { tool: provider.name }) : ''"
    :description="provider ? t('accounts.clientAuth.sheetHint', { ready: readyCount, total: entries.length }) : ''"
    :width="760"
  >
    <label v-if="liveWindows.length > 0 && entries.length > 1" class="sync-row">
      <input v-model="syncLiveWindows" type="checkbox" class="tp-checkbox" />
      <span>{{ t('accounts.clientAuth.syncLiveWindows', { count: liveWindows.length }) }}</span>
    </label>

    <EmptyState
      v-if="!entries.length && provider"
      :icon="providerIcon(provider.id) ?? 'users'"
      :title="t('accounts.clientAuth.emptyTitle', { tool: provider.name })"
      :description="t('accounts.clientAuth.emptyHint')"
    />

    <ul v-else class="list">
      <li v-for="entry in entries" :key="entry.loginAccountId" :class="{ active: entry.isDefault, muted: entry.paused }">
        <div class="main">
          <Tile :icon="provider ? providerIcon(provider.id) : undefined" size="s" />
          <div class="copy">
            <div class="top">
              <b class="tp-strong tp-ellipsis">{{ entry.account.name }}</b>
              <span v-if="entry.isDefault" class="tp-tag current">{{ t('accounts.clientAuth.currentBadge') }}</span>
              <span v-if="entry.account.plan" class="tp-tag">{{ entry.account.plan }}</span>
            </div>
            <div class="meta tp-sub">
              <StatusDot :tone="toneOf(entry)" />
              <span>{{ stateLabel(entry) }}</span>
              <template v-if="accountHint(entry.account, preferences.hideEmails)">
                <span>·</span>
                <span class="tp-ellipsis">{{ accountHint(entry.account, preferences.hideEmails) }}</span>
              </template>
            </div>
          </div>
        </div>
        <div class="ops">
          <RowOf :name="entry.account.name">
            <UiButton v-if="entry.needsLogin" size="s" icon="key" @click="reauthorize(entry)">
              {{ t('accounts.signInAgain') }}
            </UiButton>
            <UiButton
              v-else-if="!entry.isDefault && !entry.paused && rights.manages.value"
              size="s"
              icon="swap"
              :loading="busyId === entry.loginAccountId"
              :disabled="!!busyId"
              @click="activate(entry)"
            >
              {{ t('accounts.clientAuth.switchHere') }}
            </UiButton>
            <UiButton v-if="entry.ready" size="s" icon="play" :disabled="!!busyId" @click="launch(entry)">
              {{ t('accounts.drawer.open') }}
            </UiButton>
          </RowOf>
        </div>
      </li>
    </ul>

    <template v-if="rights.uses.value && provider" #footer>
      <UiButton kind="primary" wide icon="plus" @click="addAuthorized">
        {{ t('accounts.clientAuth.addAuthorized', { tool: provider.name }) }}
      </UiButton>
    </template>
  </Sheet>
</template>

<style scoped>
.sync-row {
  display: flex;
  align-items: center;
  gap: 8px;
  margin-bottom: 12px;
  padding: 9px 12px;
  border: 1px solid var(--tp-border);
  border-radius: var(--tp-radius);
  background: var(--tp-soft);
  font-size: 12.5px;
  cursor: pointer;
}

.list {
  display: flex;
  flex-direction: column;
  gap: 8px;
}

li {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  padding: 11px 13px;
  border: 1px solid var(--tp-border);
  border-radius: var(--tp-radius-card);
  background: var(--tp-surface);
}

li.active {
  border-color: var(--tp-secondary);
  background: color-mix(in srgb, var(--tp-secondary) 6%, var(--tp-surface));
}

li.muted {
  opacity: 0.7;
}

.main {
  display: flex;
  flex: 1;
  align-items: center;
  gap: 10px;
  min-width: 180px;
}

.copy {
  display: grid;
  flex: 1;
  min-width: 0;
  gap: 3px;
}

.top {
  display: flex;
  align-items: center;
  gap: 6px;
  min-width: 0;
}

.current {
  background: color-mix(in srgb, var(--tp-secondary) 16%, transparent);
  color: var(--tp-secondary);
  font-weight: 600;
}

.meta {
  display: flex;
  align-items: center;
  gap: 6px;
  min-width: 0;
  font-size: 12px;
}

.ops {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 6px;
}
</style>
