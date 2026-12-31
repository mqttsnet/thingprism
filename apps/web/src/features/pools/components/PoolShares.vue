<script setup lang="ts">
import { computed, ref } from 'vue'

import { useAccounts } from '@/features/accounts/api'
import { useAccountColors } from '@/features/accounts/colors'
import { useUsage, type Days } from '@/features/usage/api'
import { t } from '@/shared/i18n/text'
import { formatTokens } from '@/shared/lib/format'
import DrawerSection from '@/shared/ui/DrawerSection.vue'
import StackMeter from '@/shared/ui/StackMeter.vue'

import type { Pool } from '../api'
import { memberLoadShares } from '../members'

/** Which account of a pool did how much of its work in the last week. */
const props = defineProps<{ pool: Pool }>()
const accounts = useAccounts()
const hex = useAccountColors()
const NAMED = 5
const usage = useUsage(ref<Days>(7), undefined, computed(() => props.pool.members.length >= 2))
const load = computed(() => memberLoadShares(props.pool, usage.data.value?.by_account ?? [], accounts.byId.value, hex))
</script>

<template>
  <DrawerSection v-if="pool.members.length >= 2 && load.shares.length" :title="t('pools.loadShareTitle')">
    <template #action>
      <span class="tp-sub tp-number">{{ formatTokens(load.totalTokens) }} · {{ t('pools.loadShareRequests', { count: load.totalRequests }) }}</span>
    </template>
    <StackMeter :shares="load.shares" :label="t('pools.loadShareTitle')" :height="7" />
    <ul>
      <li v-for="item in load.items.slice(0, NAMED)" :key="item.id" class="tp-sub">
        <i :style="{ background: item.color }" />
        <span class="tp-ellipsis">{{ item.name }}</span>
        <b class="tp-number">{{ item.pct }}%</b>
      </li>
    </ul>
  </DrawerSection>
</template>

<style scoped>
ul {
  display: flex;
  flex-wrap: wrap;
  gap: 6px 16px;
  margin-top: 8px;
}

li {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  max-width: 200px;
}

i {
  flex: none;
  width: 8px;
  height: 8px;
  border-radius: 50%;
}

b {
  color: var(--tp-text);
  font-weight: 600;
}
</style>
