<script setup lang="ts">
import { computed, ref } from 'vue'

import type { Days } from '@/features/usage/api'
import { useWorkspaceId } from '@/shared/api/workspace'
import { t } from '@/shared/i18n/text'
import { download } from '@/shared/lib/download'
import { formatTokens } from '@/shared/lib/format'
import AsyncState from '@/shared/ui/AsyncState.vue'
import EmptyState from '@/shared/ui/EmptyState.vue'
import IconButton from '@/shared/ui/IconButton.vue'
import Segmented from '@/shared/ui/Segmented.vue'

import { teamUsageExportUrl, useTeamUsage, type UsageBy } from '../api'
import { workedText } from '../texts'
import UsageGroup from './UsageGroup.vue'

/** 用量 of what the team shares: by member or by account, never of what somebody has of their own. */
const RANGES: readonly Days[] = [1, 7, 30]
const WAYS: readonly UsageBy[] = ['member', 'account']

const workspaceId = useWorkspaceId()
const range = ref<Days | null>(30)
const way = ref<UsageBy | null>('member')
const days = computed<Days>(() => range.value ?? 30)
const by = computed<UsageBy>(() => way.value ?? 'member')
const usage = useTeamUsage(days, by)

const sums = computed(() => {
  const data = usage.data.value
  return data
    ? [
        { value: formatTokens(data.tokens), label: 'Tokens' },
        { value: workedText(data.seconds), label: t('team.usage.worked') },
        { value: String(data.people), label: t('team.usage.people') },
      ]
    : []
})
</script>

<template>
  <div class="tools">
    <Segmented v-model="way" :label="t('team.usage.by')" :options="WAYS.map((value) => ({ value, label: t(`team.usage.byWhat.${value}`) }))" />
    <span class="tp-spacer" />
    <Segmented v-model="range" :label="t('usage.range')" :options="RANGES.map((value) => ({ value, label: t(`usage.days.d${value}`) }))" />
    <IconButton icon="up2" :label="t('common.export')" @click="download(teamUsageExportUrl(workspaceId, days, by))" />
  </div>
  <AsyncState :query="usage" :what="t('team.tab.usage')">
    <EmptyState v-if="!usage.data.value?.groups.length" icon="chart" :title="t('team.usage.emptyTitle')" :description="t('team.usage.emptyHint')" />
    <template v-else>
      <dl class="sums">
        <div v-for="sum in sums" :key="sum.label">
          <dd>{{ sum.value }}</dd>
          <dt class="tp-sub">{{ sum.label }}</dt>
        </div>
      </dl>
      <UsageGroup v-for="group in usage.data.value.groups" :key="`${by}/${group.id}`" :group="group" :by="by" />
    </template>
    <p class="tp-sub note">{{ t('team.usage.note') }}</p>
  </AsyncState>
</template>

<style scoped>
.tools {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
}

.sums {
  display: flex;
  flex-wrap: wrap;
  gap: 10px 40px;
  margin: 18px 0 10px;
}

.sums div {
  display: grid;
}

dd {
  font-size: 23px;
  font-weight: 640;
  font-variant-numeric: tabular-nums;
  letter-spacing: -0.02em;
}

.note {
  max-width: 600px;
  margin-top: 16px;
  line-height: 1.6;
}
</style>
