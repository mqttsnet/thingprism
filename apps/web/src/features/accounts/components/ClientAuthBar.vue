<script setup lang="ts">
import { computed, ref } from 'vue'

import { useInstances } from '@/features/instances/api'
import { t } from '@/shared/i18n/text'
import Icon from '@/shared/ui/Icon.vue'
import StatusDot, { type Tone } from '@/shared/ui/StatusDot.vue'

import type { Account } from '../api'
import { clientAuthSummaries, type ClientAuthSummary } from '../clientAuth'
import { useVendors, type Provider } from '../vendors'
import ClientAuthSwitchSheet from './ClientAuthSwitchSheet.vue'

/** Compact AI-client authorized-account switcher strip above the account list. */
const props = defineProps<{ accounts: readonly Account[] }>()

const instances = useInstances()
const { providers, providerIcon } = useVendors()

const summaries = computed(() => clientAuthSummaries(providers.value, props.accounts, instances.data.value ?? []))
const activeProvider = ref<Provider | null>(null)
const sheetOpen = computed({
  get: () => activeProvider.value !== null,
  set: (v) => {
    if (!v) activeProvider.value = null
  },
})

function toneOf(summary: ClientAuthSummary): Tone {
  if (summary.needsLoginCount > 0 && summary.readyCount === 0) return 'error'
  if (summary.needsLoginCount > 0) return 'warn'
  if (summary.liveWindows.length > 0) return 'busy'
  return 'ok'
}
</script>

<template>
  <section v-if="summaries.length" class="client-bar" :aria-label="t('accounts.clientAuth.barLabel')">
    <span class="label tp-sub">{{ t('accounts.clientAuth.barLabel') }}</span>
    <div class="pills">
      <button
        v-for="item in summaries"
        :key="item.provider.id"
        type="button"
        class="pill"
        :title="t('accounts.clientAuth.openSwitcher', { tool: item.provider.name })"
        @click="activeProvider = item.provider"
      >
        <Icon :name="providerIcon(item.provider.id) ?? 'run'" :size="15" />
        <b class="tool">{{ item.provider.name }}</b>
        <span class="sep">·</span>
        <StatusDot :tone="toneOf(item)" />
        <span class="who tp-ellipsis">{{ item.active?.account.name ?? t('accounts.clientAuth.noneActive') }}</span>
        <span v-if="item.active?.remainingPercent !== null && item.active?.remainingPercent !== undefined" class="quota">
          {{ item.active.remainingPercent }}%
        </span>
        <span class="count" :class="{ warn: item.needsLoginCount > 0 }">
          {{ item.entries.length }}
        </span>
        <Icon name="swap" :size="12" class="swap-icon" />
      </button>
    </div>

    <ClientAuthSwitchSheet v-model:open="sheetOpen" :provider="activeProvider" />
  </section>
</template>

<style scoped>
.client-bar {
  display: flex;
  flex: none;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
  margin-bottom: 10px;
  padding: 8px 10px;
  border: 1px solid var(--tp-border);
  border-radius: var(--tp-radius-card);
  background: var(--tp-soft);
}

.label {
  flex: none;
  font-size: 12px;
  font-weight: 600;
}

.pills {
  display: flex;
  flex: 1;
  flex-wrap: wrap;
  align-items: center;
  gap: 6px;
  min-width: 0;
}

.pill {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  max-width: 280px;
  padding: 5px 9px;
  border: 1px solid var(--tp-border);
  border-radius: var(--tp-radius);
  background: var(--tp-surface);
  color: var(--tp-text);
  font-size: 12.5px;
  cursor: pointer;
  transition:
    border-color 0.14s,
    background-color 0.14s;
}

.pill:hover {
  border-color: var(--tp-secondary);
}

.tool {
  flex: none;
  font-weight: 600;
}

.sep {
  color: var(--tp-text-faint);
}

.who {
  min-width: 0;
  color: var(--tp-text-muted);
}

.quota {
  flex: none;
  font-family: var(--tp-mono);
  font-size: 11.5px;
  color: var(--tp-text-muted);
}

.count {
  flex: none;
  min-width: 18px;
  padding: 0 5px;
  border-radius: 999px;
  background: var(--tp-soft-strong);
  color: var(--tp-text-muted);
  font-family: var(--tp-mono);
  font-size: 11px;
  text-align: center;
}

.count.warn {
  background: color-mix(in srgb, var(--tp-warning) 18%, transparent);
  color: var(--tp-warning);
}

.swap-icon {
  flex: none;
  color: var(--tp-text-faint);
}
</style>
