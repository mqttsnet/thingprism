<script setup lang="ts">
import { computed } from 'vue'
import { useRouter } from 'vue-router'

import type { Account } from '@/features/accounts/api'
import { leadWindow, windowValue } from '@/features/accounts/quota'
import { needsAttention, type StateContext } from '@/features/accounts/state'
import { useVendors } from '@/features/accounts/vendors'
import { useInstances } from '@/features/instances/api'
import type { Proxy } from '@/features/proxies/api'
import { exitOf, isProblem } from '@/features/proxies/state'
import { useWorkspaceId } from '@/shared/api/workspace'
import { t } from '@/shared/i18n/text'
import Flag from '@/shared/ui/Flag.vue'
import Icon from '@/shared/ui/Icon.vue'
import StatusDot from '@/shared/ui/StatusDot.vue'

/** Quick-open strip for chat accounts (Muse, ChatGPT, Claude…) plus compact health alerts. */
const props = defineProps<{
  accounts: readonly Account[]
  proxies: ReadonlyMap<string, Proxy>
  context: StateContext
}>()

const router = useRouter()
const workspaceId = useWorkspaceId()
const instances = useInstances()
const { vendorIcon, vendorById } = useVendors()

const chatAccounts = computed(() =>
  props.accounts
    .filter((a) => a.status !== 'paused' && (vendorById.value.get(a.vendor_id)?.chat || a.logins.some((l) => l.use === 'chat')))
    .slice(0, 8),
)

const proxyProblems = computed(() => [...props.proxies.values()].filter(isProblem).length)
const accountProblems = computed(() => props.accounts.filter((a) => needsAttention(a, props.context)).length)
const failedWindows = computed(() => (instances.data.value ?? []).filter((w) => w.state === 'failed').length)
const hasAlerts = computed(() => proxyProblems.value > 0 || accountProblems.value > 0 || failedWindows.value > 0)
const shown = computed(() => chatAccounts.value.length > 0 || hasAlerts.value)

const page = (name: string, query?: Record<string, string>) => ({
  name,
  params: { workspaceId: workspaceId.value },
  query,
})

function quotaOf(account: Account): string {
  const lead = leadWindow(account)
  if (!lead || (lead.remaining == null && !lead.amount)) return ''
  return windowValue(lead)
}

function flagOf(account: Account): string | undefined {
  const proxy = account.proxy_id ? props.proxies.get(account.proxy_id) : undefined
  return proxy ? (exitOf(proxy)?.country ?? undefined) : undefined
}
</script>

<template>
  <div v-if="shown" class="strip">
    <div v-if="hasAlerts" class="alerts">
      <button v-if="proxyProblems" type="button" class="pill warn" @click="router.push(page('proxies'))">
        <StatusDot tone="error" />
        <span>{{ t('overview.alertProxies', { count: proxyProblems }) }}</span>
      </button>
      <button v-if="accountProblems" type="button" class="pill warn" @click="router.push(page('accounts'))">
        <StatusDot tone="warn" />
        <span>{{ t('overview.alertAccounts', { count: accountProblems }) }}</span>
      </button>
      <button v-if="failedWindows" type="button" class="pill warn" @click="router.push(page('instances'))">
        <StatusDot tone="error" />
        <span>{{ t('overview.alertWindows', { count: failedWindows }) }}</span>
      </button>
    </div>
    <div v-if="chatAccounts.length && router.hasRoute('chat')" class="chats">
      <span class="label tp-sub">{{ t('overview.quickChat') }}</span>
      <div class="chips">
        <button
          v-for="account in chatAccounts"
          :key="account.id"
          type="button"
          class="chip"
          :title="t('overview.openChat', { name: account.name })"
          @click="router.push(page('chat', { id: account.id }))"
        >
          <Icon :name="vendorIcon(account.vendor_id)" :size="15" />
          <span class="name tp-ellipsis">{{ account.name }}</span>
          <Flag v-if="flagOf(account)" :country="flagOf(account)" size="xs" />
          <span v-if="quotaOf(account)" class="quota tp-number">{{ quotaOf(account) }}</span>
        </button>
      </div>
    </div>
  </div>
</template>

<style scoped>
.strip {
  display: grid;
  flex: none;
  gap: 8px;
  margin-top: 10px;
}

.alerts,
.chats {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
}

.label {
  flex: none;
  font-size: 12px;
}

.chips {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
}

.pill,
.chip {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  max-width: 220px;
  height: 30px;
  padding: 0 10px;
  border-radius: var(--tp-radius);
  background: var(--tp-soft);
  color: var(--tp-text);
  font-size: 12.5px;
  cursor: pointer;
  transition: background-color 0.15s;
}

.pill:hover,
.chip:hover {
  background: var(--tp-soft-strong);
}

.name {
  min-width: 0;
  font-weight: 500;
}

.quota {
  color: var(--tp-text-muted);
  font-size: 11.5px;
}
</style>
