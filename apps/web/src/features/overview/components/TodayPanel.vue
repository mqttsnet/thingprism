<script setup lang="ts">
import { computed, ref } from 'vue'

import type { Account } from '@/features/accounts/api'
import { useAccounts } from '@/features/accounts/api'
import { useAccountColors } from '@/features/accounts/colors'
import { useVendors } from '@/features/accounts/vendors'
import type { Usage } from '@/features/usage/api'
import { useWorkspaceId } from '@/shared/api/workspace'
import { t } from '@/shared/i18n/text'
import { formatTokens } from '@/shared/lib/format'
import { untilText } from '@/shared/lib/time'
import { useBox } from '@/shared/lib/useBox'

import { hoursOf, nextResets, withoutResets, type Hour } from '../statistics'
import HoursChart from './HoursChart.vue'
import ShortList, { type ShortLine } from './ShortList.vue'

/** What the day has been so far: hour by hour, who was used most, and whose quota comes back next. */
const props = defineProps<{ usage: Usage | undefined; /** Heard of since the usage was asked for. */ extra: number; accounts: readonly Account[]; now: Date }>()
/** At least so many lines; as many as fit where there is more room. */
const LEAST_LINES = 4
const MOST_LINES = 12
const LINE = 22
const HEADING = 45

const root = ref<HTMLElement | null>(null)
const hoveredHour = ref<Hour | null>(null)
const box = useBox(() => root.value)
const lines = computed(() => Math.min(MOST_LINES, Math.max(LEAST_LINES, Math.floor(((box.value?.height ?? 0) - HEADING) / LINE))))

const hoveredHourText = computed(() => {
  const h = hoveredHour.value
  if (!h) return ''
  return t(h.state === 'ahead' ? 'overview.hours.ahead' : 'overview.hours.of', { hour: h.hour, tokens: formatTokens(h.tokens) })
})

const workspaceId = useWorkspaceId()
const { byId } = useAccounts()
const hex = useAccountColors()
const { vendorIcon, providerIcon } = useVendors()

const accountLink = (id: string) => ({ name: 'accounts', params: { workspaceId: workspaceId.value }, query: { id } })
const usageLink = computed(() => ({ name: 'usage', params: { workspaceId: workspaceId.value } }))

const hours = computed(() => hoursOf(props.usage?.hours ?? [], props.extra))
const most = computed((): ShortLine[] => {
  const rows = [...(props.usage?.by_account ?? [])].filter((r) => r.total.total > 0).sort((a, b) => b.total.total - a.total.total)
  return rows.slice(0, lines.value).map((row, i) => {
    const account = row.id ? byId.value.get(row.id) : undefined
    return {
      key: row.id ?? `none-${i}`,
      icon: account ? vendorIcon(account.vendor_id) : providerIcon(row.provider),
      name: account?.name ?? row.name,
      value: formatTokens(row.total.total),
      share: (row.total.total / rows[0]!.total.total) * 100,
      color: account ? `color-mix(in oklab, ${hex(account.color)} 68%, var(--tp-text-muted))` : undefined,
      to: account ? accountLink(account.id) : undefined,
    }
  })
})
const resets = computed((): ShortLine[] =>
  nextResets(props.accounts, props.now, lines.value).map(({ account, at }) => ({
    key: account.id,
    icon: vendorIcon(account.vendor_id),
    name: account.name,
    value: untilText(at, props.now),
    to: accountLink(account.id),
  })),
)
</script>

<template>
  <div ref="root" class="today">
    <section>
      <div class="section-head">
        <h2><RouterLink :to="usageLink" class="head-link">{{ t('overview.hours.title') }}</RouterLink></h2>
        <span v-if="hoveredHourText" class="tp-sub tp-number hover-readout">{{ hoveredHourText }}</span>
      </div>
      <HoursChart :hours="hours" @hover="hoveredHour = $event" />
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
  flex: 1 1 172px;
  grid-template-columns: 1.35fr 1.25fr 1fr;
  gap: 28px;
  min-height: 172px;
  max-height: 340px;
  margin-top: auto;
  padding: 14px 0 4px;
}

section {
  display: flex;
  flex-direction: column;
  min-width: 0;
  min-height: 0;
}

.section-head {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
  gap: 8px;
  margin-bottom: 7px;
}

.section-head h2 {
  margin-bottom: 0;
}

.hover-readout {
  font-size: 11.5px;
  white-space: nowrap;
}

h2 {
  margin-bottom: 7px;
  color: var(--tp-text-muted);
  font-size: 12.5px;
  font-weight: 500;
}

.head-link {
  color: inherit;
  text-decoration: none;
  transition: color 0.14s;
}

.head-link:hover {
  color: var(--tp-text);
}

@container page (max-width: 43rem) {
  .today {
    flex: none;
    grid-template-columns: minmax(0, 1fr);
    gap: 20px;
    max-height: none;
  }
}

@media (max-width: 760px) {
  .today {
    flex: none;
    grid-template-columns: minmax(0, 1fr);
    gap: 20px;
    max-height: none;
  }
}
</style>
