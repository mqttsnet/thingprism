<script setup lang="ts">
import { computed, ref } from 'vue'

import { useWorkspaceId } from '@/shared/api/workspace'
import { t } from '@/shared/i18n/text'
import { download } from '@/shared/lib/download'
import { formatTokens } from '@/shared/lib/format'
import { useQueryParam } from '@/shared/lib/useQueryParam'
import AsyncState from '@/shared/ui/AsyncState.vue'
import EmptyState from '@/shared/ui/EmptyState.vue'
import IconButton from '@/shared/ui/IconButton.vue'
import PageHead from '@/shared/ui/PageHead.vue'
import Segmented from '@/shared/ui/Segmented.vue'
import StatLink from '@/shared/ui/StatLink.vue'

import { exportUrl, useUsage, type Days } from '../api'
import TokenParts from '../components/TokenParts.vue'
import UsageChart from '../components/UsageChart.vue'
import UsageTable from '../components/UsageTable.vue'
import { cachedPercent } from '../parts'

/** 用量: tokens only, as the vendors report them. What nobody reported is counted, never guessed. */
const RANGES: readonly Days[] = [1, 7, 30]
const GROUPS = ['account', 'project', 'model', 'device'] as const

const workspaceId = useWorkspaceId()
const range = ref<Days | null>(7)
const days = computed<Days>(() => range.value ?? 7)
const usage = useUsage(days)

const tab = useQueryParam<(typeof GROUPS)[number]>('by')
const group = computed({ get: () => tab.value ?? 'account', set: (value) => (tab.value = value === 'account' ? null : value) })
const rows = computed(() => usage.data.value?.[`by_${group.value}`] ?? [])
/** By computer only where there are several: with one it says nothing. */
const groups = computed(() => GROUPS.filter((by) => by !== 'device' || (usage.data.value?.by_device.length ?? 0) > 1))
const cached = computed(() => (usage.data.value ? cachedPercent(usage.data.value.total) : null))
</script>

<template>
  <PageHead :title="t('nav.usage')">
    <Segmented v-model="range" :label="t('usage.range')" :options="RANGES.map((value) => ({ value, label: t(`usage.days.d${value}`) }))" />
    <IconButton icon="up2" :label="t('common.export')" @click="download(exportUrl(workspaceId, days))" />
  </PageHead>
  <AsyncState :query="usage" :what="t('nav.usage')">
    <EmptyState v-if="!usage.data.value?.requests" icon="chart" :title="t('usage.emptyTitle')" :description="t('usage.emptyHint')" />
    <div v-else class="tp-scroll">
      <div class="stats">
        <StatLink :value="formatTokens(usage.data.value.total.total)" label="Tokens" />
        <StatLink :value="usage.data.value.requests.toLocaleString()" :label="t('usage.requests')" />
        <StatLink v-if="cached !== null" :value="`${cached}%`" :label="t('usage.fromCache')" />
      </div>
      <TokenParts :total="usage.data.value.total" />
      <UsageChart :series="usage.data.value.series" :days="days" />
      <div class="tools">
        <Segmented v-model="group" :label="t('usage.by')" :options="groups.map((value) => ({ value, label: t(`usage.group.${value}.by`) }))" />
        <span class="tp-spacer" />
        <span v-if="usage.data.value.unknown_requests" class="tp-sub" :title="t('usage.unknownHint')">
          {{ t('usage.unknown', { count: usage.data.value.unknown_requests }) }}
        </span>
      </div>
      <UsageTable :rows="rows" :heading="t(`usage.group.${group}.name`)" />
      <p class="tp-sub note">{{ t('usage.note') }}</p>
    </div>
  </AsyncState>
</template>

<style scoped>
.stats {
  display: flex;
  gap: 34px;
  margin: 14px 0 18px;
}

.tools {
  display: flex;
  align-items: center;
  gap: 12px;
  margin: 24px 0 8px;
}

.note {
  margin: 12px 0 4px;
}
</style>
