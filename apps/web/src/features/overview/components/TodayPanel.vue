<script setup lang="ts">
import { computed } from 'vue'

import type { Account } from '@/features/accounts/api'
import { useAccounts } from '@/features/accounts/api'
import { useVendors } from '@/features/accounts/vendors'
import type { Usage } from '@/features/usage/api'
import { t } from '@/shared/i18n/text'
import { formatTokens } from '@/shared/lib/format'
import { untilText } from '@/shared/lib/time'

import { hoursOf, nextResets, withoutResets } from '../statistics'
import HoursChart from './HoursChart.vue'
import ShortList, { type ShortLine } from './ShortList.vue'

/** What the day has been so far: hour by hour, who was used most, and whose quota comes back next. */
const props = defineProps<{ usage: Usage | undefined; /** Heard of since the usage was asked for. */ extra: number; accounts: readonly Account[]; now: Date }>()
const LINES = 4

const { byId } = useAccounts()
const { vendorIcon, providerIcon } = useVendors()

const hours = computed(() => hoursOf(props.usage?.hours ?? [], props.extra))
const most = computed((): ShortLine[] => {
  const rows = [...(props.usage?.by_account ?? [])].filter((r) => r.total.total > 0).sort((a, b) => b.total.total - a.total.total)
  return rows.slice(0, LINES).map((row, i) => {
    const account = row.id ? byId.value.get(row.id) : undefined
    return {
      key: row.id ?? `none-${i}`,
      icon: account ? vendorIcon(account.vendor_id) : providerIcon(row.provider),
      name: account?.name ?? row.name,
      value: formatTokens(row.total.total),
      share: (row.total.total / rows[0]!.total.total) * 100,
    }
  })
})
const resets = computed((): ShortLine[] =>
  nextResets(props.accounts, props.now, LINES).map(({ account, at }) => ({
    key: account.id,
    icon: vendorIcon(account.vendor_id),
    name: account.name,
    value: untilText(at, props.now),
  })),
)
</script>

<template>
  <div class="today">
    <section>
      <h2>{{ t('overview.hours.title') }}</h2>
      <HoursChart :hours="hours" />
    </section>
    <section>
      <h2>{{ t('overview.mostUsed') }}</h2>
      <ShortList :lines="most" :empty="t('overview.nothingToday')" />
    </section>
    <section>
      <h2>{{ t('overview.nextResets') }}</h2>
      <ShortList :lines="resets" :empty="t(`overview.noResets.${withoutResets(accounts)}`)" />
    </section>
  </div>
</template>

<style scoped>
.today {
  display: grid;
  flex: none;
  grid-template-columns: 1.35fr 1.25fr 1fr;
  gap: 28px;
  margin-top: auto;
  padding: 14px 0 4px;
}

section {
  min-width: 0;
}

h2 {
  margin-bottom: 7px;
  color: var(--tp-text-muted);
  font-size: 12.5px;
  font-weight: 500;
}

@container page (max-width: 43rem) {
  .today {
    grid-template-columns: minmax(0, 1fr);
    gap: 20px;
  }
}

@media (max-width: 760px) {
  .today {
    grid-template-columns: minmax(0, 1fr);
    gap: 20px;
  }
}
</style>
