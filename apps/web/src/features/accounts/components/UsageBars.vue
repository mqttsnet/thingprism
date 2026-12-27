<script setup lang="ts">
import { computed, ref, toRef } from 'vue'

import { useUsage, type Days } from '@/features/usage/api'
import { t } from '@/shared/i18n/text'
import { formatTokens } from '@/shared/lib/format'
import { dayText } from '@/shared/lib/time'

/** Tokens an account used on each of the last seven days; left out while there is nothing to show. */
const props = defineProps<{ accountId: string }>()
const usage = useUsage(ref<Days>(7), toRef(props, 'accountId'))

const LOWEST = 4
const days = computed(() => {
  const series = (usage.data.value?.series ?? []).map((point) => ({
    at: point.at,
    tokens: Object.values(point.by_provider).reduce((sum, n) => sum + n, 0),
  }))
  const most = Math.max(...series.map((d) => d.tokens), 1)
  return series.map((d) => ({ ...d, height: `${Math.max(LOWEST, (d.tokens / most) * 100)}%` }))
})
const any = computed(() => days.value.some((d) => d.tokens > 0))
</script>

<template>
  <section v-if="any" class="usage">
    <h3 class="tp-heading">{{ t('accounts.drawer.usage') }}</h3>
    <ol>
      <li
        v-for="day in days"
        :key="day.at"
        :style="{ height: day.height }"
        :title="t('accounts.drawer.usageTokens', { day: dayText(day.at), tokens: formatTokens(day.tokens) })"
      >
        <span class="tp-visually-hidden">{{ t('accounts.drawer.usageTokens', { day: dayText(day.at), tokens: formatTokens(day.tokens) }) }}</span>
      </li>
    </ol>
  </section>
</template>

<style scoped>
.usage {
  margin-bottom: 22px;
}

ol {
  display: flex;
  align-items: flex-end;
  gap: 5px;
  height: 44px;
  margin-top: 8px;
}

li {
  flex: 1;
  border-radius: var(--tp-radius-xs);
  background: var(--tp-soft-strong);
  transition: height var(--tp-spring-time) var(--tp-spring);
}

li:last-child {
  background: var(--tp-secondary);
}
</style>
