<script setup lang="ts">
import { computed, ref } from 'vue'
import { useRouter } from 'vue-router'

import { useWorkspaceId } from '@/shared/api/workspace'
import { t } from '@/shared/i18n/text'
import { expiryText } from '@/shared/lib/time'
import EmptyState from '@/shared/ui/EmptyState.vue'
import { RowOf } from '@/shared/ui/row'
import Sheet from '@/shared/ui/Sheet.vue'
import StatusDot from '@/shared/ui/StatusDot.vue'
import Tile from '@/shared/ui/Tile.vue'
import UiButton from '@/shared/ui/UiButton.vue'

import type { Account } from '../api'
import { diagnoseAccounts, type HealthFinding } from '../health'
import { leftText } from '../quota'
import { useSignInFlow } from '../signInFlow'
import { accountState, stateText, type StateContext } from '../state'
import { useAccountActions } from '../useAccountActions'
import { useAccountRights } from '../useAccountRights'
import { useVendors } from '../vendors'

/** One-click health checkup sheet listing every account issue with a direct fix action. */
const props = defineProps<{ accounts: readonly Account[]; context: StateContext }>()
const emit = defineEmits<{ openAccount: [id: string] }>()
const open = defineModel<boolean>('open', { required: true })

const router = useRouter()
const workspaceId = useWorkspaceId()
const { vendorIcon, providerById } = useVendors()
const rights = useAccountRights()
const actions = useAccountActions()
const signIn = useSignInFlow()

const report = computed(() => diagnoseAccounts(props.accounts, props.context))
const waking = ref(false)
const refreshing = ref(false)

async function wakeAll() {
  if (!report.value.coolingAccounts.length) return
  waking.value = true
  await actions.wake(report.value.coolingAccounts)
  waking.value = false
}

async function refreshAll() {
  refreshing.value = true
  await actions.refresh(props.accounts)
  refreshing.value = false
}

function detailOf(f: HealthFinding): string {
  if (f.kind === 'expired' && f.daysLeft !== undefined) return expiryText(f.daysLeft)
  if (f.kind === 'low') return leftText(f.account)
  const state = accountState(f.account, props.context)
  return stateText(state, f.account)
}

function fix(f: HealthFinding) {
  if (f.kind === 'sign_in') {
    open.value = false
    signIn.open({ kind: 'login', account: f.account, use: providerById.value.get(f.account.provider)?.use ?? 'work' })
    return
  }
  if (f.kind === 'proxy') {
    open.value = false
    if (f.account.proxy_id) {
      void router.push({ name: 'proxies', params: { workspaceId: workspaceId.value }, query: { id: f.account.proxy_id } })
    } else {
      void actions.setProxy([f.account])
    }
    return
  }
  if (f.kind === 'expired') {
    void actions.setExpiry(f.account)
    return
  }
  if (f.kind === 'cooling') {
    void actions.wakeOne(f.account)
    return
  }
  open.value = false
  emit('openAccount', f.account.id)
}

function actionLabel(kind: HealthFinding['kind']): string {
  if (kind === 'sign_in') return t('accounts.signInAgain')
  if (kind === 'proxy') return t('launch.changeProxy')
  if (kind === 'expired') return t('accounts.health.fixExpiry')
  if (kind === 'cooling') return t('accounts.action.wake')
  return t('common.details')
}
</script>

<template>
  <Sheet
    v-model:open="open"
    :title="t('accounts.health.title')"
    :description="t('accounts.health.summary', { healthy: report.healthyAccounts, total: report.totalAccounts })"
    :width="780"
  >
    <div v-if="report.findings.length" class="quick-bar">
      <UiButton v-if="rights.uses.value && report.coolingAccounts.length" size="s" icon="play" :loading="waking" @click="wakeAll">
        {{ t('accounts.health.wakeAll', { count: report.coolingAccounts.length }) }}
      </UiButton>
      <UiButton v-if="rights.uses.value" size="s" icon="refresh" :loading="refreshing" @click="refreshAll">
        {{ t('accounts.refresh') }}
      </UiButton>
    </div>

    <EmptyState
      v-if="!report.findings.length"
      icon="check"
      good
      :title="t('accounts.health.allGood')"
      :description="t('accounts.health.allGoodHint')"
    >
      <UiButton v-if="rights.uses.value" icon="refresh" :loading="refreshing" @click="refreshAll">
        {{ t('accounts.refresh') }}
      </UiButton>
    </EmptyState>

    <ul v-else class="findings">
      <li v-for="finding in report.findings" :key="finding.key" class="row">
        <Tile :icon="vendorIcon(finding.account.vendor_id)" size="s" />
        <div class="copy">
          <b class="tp-strong tp-ellipsis">{{ finding.account.name }}</b>
          <span class="tp-sub reason">
            <StatusDot :tone="finding.severity === 'error' ? 'error' : 'warn'" />
            {{ t(`accounts.health.kind.${finding.kind}`) }} · {{ detailOf(finding) }}
          </span>
        </div>
        <RowOf :name="finding.account.name">
          <UiButton
            v-if="rights.mayChange(finding.account) || finding.kind === 'low' || finding.kind === 'proxy'"
            size="s"
            @click="fix(finding)"
          >
            {{ actionLabel(finding.kind) }}
          </UiButton>
        </RowOf>
      </li>
    </ul>
  </Sheet>
</template>

<style scoped>
.quick-bar {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  margin-bottom: 12px;
}

.findings {
  display: grid;
  gap: 8px;
}

.row {
  display: flex;
  align-items: center;
  gap: 11px;
  padding: 10px 12px;
  border: 1px solid var(--tp-border);
  border-radius: var(--tp-radius);
  background: var(--tp-surface);
}

.copy {
  display: grid;
  flex: 1;
  min-width: 0;
  gap: 2px;
}

.reason {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  font-size: 12px;
}
</style>
