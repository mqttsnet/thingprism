<script setup lang="ts">
import { computed } from 'vue'

import { useVendors } from '@/features/accounts/vendors'
import { t } from '@/shared/i18n/text'
import { formatTokens } from '@/shared/lib/format'
import Icon from '@/shared/ui/Icon.vue'
import Meter from '@/shared/ui/Meter.vue'

import type { UsageRow } from '../api'
import { PARTS } from '../parts'
import { rowName } from '../texts'

/** Who or what used the tokens, the largest first. */
const props = defineProps<{ rows: readonly UsageRow[]; heading: string }>()
const { providerIcon } = useVendors()
const highest = computed(() => Math.max(1, ...props.rows.map((r) => r.total.total)))
</script>

<template>
  <table class="tp-table">
    <thead>
      <tr>
        <th>{{ heading }}</th>
        <th>{{ t('usage.total') }}</th>
        <th v-for="{ key } in PARTS" :key="key" class="col-low">{{ t(`usage.part.${key}`) }}</th>
        <th><span class="tp-visually-hidden">{{ t('usage.share') }}</span></th>
      </tr>
    </thead>
    <tbody>
      <tr v-for="(row, i) in rows" :key="row.id ?? `${row.name}/${i}`">
        <td>
          <span class="who"><Icon v-if="providerIcon(row.provider)" :name="providerIcon(row.provider)!" :size="16" /><b class="tp-strong">{{ rowName(row.name) }}</b></span>
        </td>
        <td class="tp-number"><b class="tp-strong">{{ formatTokens(row.total.total) }}</b></td>
        <td v-for="{ key } in PARTS" :key="key" class="col-low tp-sub tp-number">{{ formatTokens(row.total[key]) }}</td>
        <td class="share"><Meter :value="(row.total.total / highest) * 100" :label="rowName(row.name)" :height="5" /></td>
      </tr>
    </tbody>
  </table>
</template>

<style scoped>
.who {
  display: inline-flex;
  align-items: center;
  gap: 8px;
}

.share {
  width: 150px;
}
</style>
