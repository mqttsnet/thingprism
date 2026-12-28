<script setup lang="ts">
import { computed } from 'vue'

import { useWorkspaceId } from '@/shared/api/workspace'
import { t } from '@/shared/i18n/text'
import { formatTokens } from '@/shared/lib/format'

import { curvePath, type comparison } from '../statistics'
import { SAMPLES } from '../useMinute'

/** The four numbers at the top. The first three move while something runs. */
const props = defineProps<{
  tokens: number
  requests: number
  compared: ReturnType<typeof comparison>
  minute: number
  samples: readonly number[]
  usable: number
  accounts: number
}>()

const workspaceId = useWorkspaceId()
const page = (name: string) => ({ name, params: { workspaceId: workspaceId.value } })
const curve = computed(() => curvePath(props.samples, 76, 24, SAMPLES))
const against = computed(() => props.compared && t(`overview.compared.${props.compared.kind}`, { value: props.compared.value }))
</script>

<template>
  <div class="numbers">
    <RouterLink :to="page('usage')" class="first">
      <b>{{ formatTokens(tokens, true) }}</b>
      <span class="tp-sub">{{ [t('overview.tokensToday'), against].filter(Boolean).join(' · ') }}</span>
    </RouterLink>
    <div>
      <b>
        {{ formatTokens(minute, true) }}
        <svg viewBox="0 0 76 24" aria-hidden="true"><path :d="curve" /></svg>
      </b>
      <span class="tp-sub">{{ t('overview.lastMinute') }}</span>
    </div>
    <RouterLink :to="page('usage')">
      <b>{{ requests.toLocaleString() }}</b>
      <span class="tp-sub">{{ t('overview.requestsToday') }}</span>
    </RouterLink>
    <RouterLink :to="page('accounts')">
      <b>{{ usable }}<small> / {{ accounts }}</small></b>
      <span class="tp-sub">{{ t('overview.usable') }}</span>
    </RouterLink>
  </div>
</template>

<style scoped>
.numbers {
  display: grid;
  flex: none;
  grid-template-columns: 1.35fr 1.25fr 1fr 1fr;
  gap: 12px 28px;
  margin-top: 8px;
}

.numbers > * {
  display: flex;
  flex-direction: column;
  justify-content: flex-end;
  gap: 2px;
  color: inherit;
  text-decoration: none;
}

b {
  display: flex;
  align-items: baseline;
  gap: 12px;
  font-size: 24px;
  font-weight: 620;
  font-variant-numeric: tabular-nums;
  letter-spacing: -0.022em;
  line-height: 1.25;
}

.first b {
  font-size: 32px;
  line-height: 0.98;
}

small {
  margin-left: -6px;
  color: var(--tp-text-muted);
  font-size: 15px;
  font-weight: 500;
  letter-spacing: 0;
}

a:hover .tp-sub {
  color: var(--tp-text);
}

svg {
  align-self: center;
  width: 76px;
  height: 24px;
  overflow: visible;
}

path {
  fill: none;
  stroke: var(--tp-secondary);
  stroke-width: 1.6;
  stroke-linecap: round;
  stroke-linejoin: round;
}

@container page (max-width: 43rem) {
  .numbers {
    grid-template-columns: 1fr 1fr;
  }
}

@media (max-width: 760px) {
  .numbers {
    grid-template-columns: 1fr 1fr;
  }
}
</style>
