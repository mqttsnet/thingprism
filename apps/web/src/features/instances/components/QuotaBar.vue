<script setup lang="ts">
import { computed, ref } from 'vue'
import { useRouter } from 'vue-router'

import { useLook } from '@/app/look'
import { useAccounts } from '@/features/accounts/api'
import { useAccountColors } from '@/features/accounts/colors'
import { leadWindow, leftText } from '@/features/accounts/quota'
import { meterColor } from '@/features/accounts/state'
import { useAccountContext } from '@/features/accounts/useAccountContext'
import { useVendors } from '@/features/accounts/vendors'
import { useWebViews } from '@/features/chat/api'
import { t } from '@/shared/i18n/text'
import { sinceText } from '@/shared/lib/time'
import Icon from '@/shared/ui/Icon.vue'
import Meter from '@/shared/ui/Meter.vue'
import Popover from '@/shared/ui/Popover.vue'

import { useInstances } from '../api'
import { accountsInUse, type AccountInUse } from '../inUse'
import QuotaCard from './QuotaCard.vue'

/** 底部额度条: what the accounts in use (work windows and open chat tabs) still have. Nothing active, nothing shows. */
const MOST = 6
const router = useRouter()
const look = useLook()
const windows = useInstances()
const webViews = useWebViews(computed(() => router.hasRoute('chat')))
const accounts = useAccounts()
const { context } = useAccountContext()
const { vendorIcon } = useVendors()
const hex = useAccountColors()

const inUse = computed(() =>
  look.look.quotaBar ? accountsInUse(windows.data.value ?? [], accounts.byId.value, webViews.data.value ?? []).slice(0, MOST) : [],
)
const left = ({ account, login }: AccountInUse) => {
  const quota = login.quota?.windows?.length ? login.quota : account.quota
  return leadWindow({ quota })?.remaining ?? null
}

const chosenId = ref<string | null>(null)
const anchor = ref<HTMLElement | null>(null)
const chosen = computed(() => inUse.value.find((x) => x.id === chosenId.value))
const open = computed({ get: () => !!chosen.value, set: (is) => is || (chosenId.value = null) })

function toggle(id: string, event: MouseEvent) {
  anchor.value = event.currentTarget as HTMLElement
  chosenId.value = chosenId.value === id ? null : id
}
</script>

<template>
  <footer v-if="inUse.length" class="bar" :aria-label="t('windows.inUse')">
    <button
      v-for="entry in inUse"
      :key="entry.id"
      type="button"
      :aria-expanded="chosenId === entry.id"
      :title="`${entry.account.name} · ${leftText({ quota: entry.login.quota })}`"
      @click="toggle(entry.id, $event)"
    >
      <i :style="{ background: hex(entry.account.color) }" />
      <Icon :name="vendorIcon(entry.account.vendor_id) ?? 'users'" :size="15" />
      <b class="tp-ellipsis">{{ entry.account.name }}</b>
      <template v-if="left(entry) !== null">
        <Meter :value="left(entry)" :label="entry.account.name" :height="4" :color="meterColor(entry.account, left(entry), context.lowPercent)" class="meter" />
        <span class="tp-number">{{ left(entry) }}%</span>
      </template>
    </button>
    <span class="when">{{ t('overview.updated', { when: sinceText(new Date(accounts.dataUpdatedAt.value), context.now) }) }}</span>
    <Popover v-model:open="open" :anchor="anchor" :label="chosen?.account.name ?? ''" :width="320">
      <QuotaCard v-if="chosen" :entry="chosen" :context="context" @done="open = false" />
    </Popover>
  </footer>
</template>

<style scoped>
.bar {
  display: flex;
  flex: none;
  align-items: center;
  gap: 4px;
  overflow: hidden;
  height: 34px;
  padding: 0 6px;
}

.when {
  flex: 1;
  padding: 0 8px;
  color: var(--tp-text-muted);
  font-size: 12px;
  text-align: right;
  white-space: nowrap;
}

button {
  display: flex;
  align-items: center;
  gap: 7px;
  height: 28px;
  padding: 0 10px;
  border-radius: var(--tp-radius-m);
  color: var(--tp-text-muted);
  font-size: 12.5px;
  transition:
    transform var(--tp-spring-time) var(--tp-spring),
    background-color 0.16s;
}

button:hover,
button[aria-expanded='true'] {
  background: var(--tp-surface);
  color: var(--tp-text);
}

button:active {
  transform: scale(0.97);
  transition-duration: 0.06s;
}

i {
  width: 7px;
  height: 7px;
  border-radius: 50%;
}

b {
  max-width: 110px;
  font-weight: 500;
}

.meter {
  width: 46px;
}
</style>
