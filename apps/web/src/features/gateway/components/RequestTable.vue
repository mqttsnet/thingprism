<script setup lang="ts">
import { computed, ref, watch } from 'vue'

import { useAccounts } from '@/features/accounts/api'
import { traceLog } from '@/shared/api/attempt'
import { useWorkspaceId } from '@/shared/api/workspace'
import { reasonText } from '@/shared/i18n/reasons'
import { t } from '@/shared/i18n/text'
import { download } from '@/shared/lib/download'
import { formatTokens } from '@/shared/lib/format'
import { dateTimeText, elapsedText, stampText } from '@/shared/lib/time'
import AsyncState from '@/shared/ui/AsyncState.vue'
import EmptyState from '@/shared/ui/EmptyState.vue'
import IconButton from '@/shared/ui/IconButton.vue'
import SearchField from '@/shared/ui/SearchField.vue'
import Segmented from '@/shared/ui/Segmented.vue'
import SelectField from '@/shared/ui/SelectField.vue'
import UiButton from '@/shared/ui/UiButton.vue'

import {
  gatewayRequestsExportUrl,
  useGateway,
  useGatewayApps,
  useGatewayRequests,
  useGatewayRequestStats,
  type GatewayRequest,
  type GatewayRequestOriginFilter,
  type GatewayRequestStatusFilter,
} from '../api'
import RouteSteps from './RouteSteps.vue'

/** 请求记录: when, who, which model, whose key answered, with 24h KPI strip, filters and TTFT. */
defineProps<{ now: Date }>()

const statusFilter = ref<GatewayRequestStatusFilter | null>('all')
const originFilter = ref<GatewayRequestOriginFilter>('all')
const appFilter = ref('')
const modelQuery = ref('')
const limit = ref(50)

watch([statusFilter, originFilter, appFilter, modelQuery], () => {
  limit.value = 50
})

const filters = computed(() => ({
  status: statusFilter.value ?? 'all',
  origin: originFilter.value,
  appId: appFilter.value || null,
  model: modelQuery.value,
  limit: limit.value,
}))

const workspaceId = useWorkspaceId()
const gateway = useGateway()
const apps = useGatewayApps()
const requests = useGatewayRequests(filters)
const stats = useGatewayRequestStats(() => appFilter.value || null)
const accounts = useAccounts()

/** Two keys of one vendor look the same; their names tell them apart. */
const stepsOf = (r: GatewayRequest) =>
  r.route.map((step) => ({ ...step, name: accounts.byId.value.get(step.account_id ?? '')?.name }))

const FAILED_FROM = 400
const failed = (r: GatewayRequest) => r.status >= FAILED_FROM && r.status !== 499
const why = (r: GatewayRequest) => reasonText(r.note) || (failed(r) ? t('gateway.requestFailed', { status: r.status }) : '')

const successRate = computed(() => {
  const s = stats.data.value
  if (!s) return null
  const counted = s.succeeded + s.failed
  if (!counted) return null
  return Math.round((s.succeeded / counted) * 1000) / 10
})

const appOptions = computed(() => [
  { value: '', label: t('gateway.filter.allApps') },
  ...(apps.data.value ?? []).map((a) => ({ value: a.id, label: a.name })),
])

const showOriginFilter = computed(
  () =>
    (gateway.data.value && gateway.data.value.scope !== 'local') ||
    originFilter.value !== 'all' ||
    (requests.data.value ?? []).some((r) => r.client_scope === 'lan' || r.client_scope === 'remote'),
)

const originOptions = computed(() => [
  { value: 'all', label: t('gateway.origin.all') },
  { value: 'local', label: t('gateway.origin.local') },
  { value: 'lan', label: t('gateway.origin.lan') },
  { value: 'remote', label: t('gateway.origin.remote') },
])

function originText(r: GatewayRequest): string {
  if (!r.client_scope) return ''
  if (r.client_scope === 'local') return showOriginFilter.value ? t('gateway.origin.local') : ''
  if (r.client_scope === 'lan') return r.client_ip ? t('gateway.origin.lanWithIp', { ip: r.client_ip }) : t('gateway.origin.lan')
  return r.client_ip ? t('gateway.origin.remoteWithIp', { ip: r.client_ip }) : t('gateway.origin.remote')
}

const hasMore = computed(() => (requests.data.value?.length ?? 0) >= limit.value && limit.value < 200)
</script>

<template>
  <div v-if="stats.data.value && stats.data.value.total > 0" class="stats-strip">
    <div class="stat">
      <span class="tp-sub">{{ t('gateway.stats.successRate') }}</span>
      <b class="tp-number">{{ successRate !== null ? `${successRate}%` : '—' }}</b>
      <span v-if="stats.data.value.cancelled > 0" class="tp-sub">
        {{ t('gateway.stats.cancelled', { count: stats.data.value.cancelled }) }}
      </span>
    </div>
    <div class="stat">
      <span class="tp-sub">{{ t('gateway.stats.fallbacks') }}</span>
      <b class="tp-number">{{ stats.data.value.fell_back }}</b>
    </div>
    <div class="stat">
      <span class="tp-sub">{{ t('gateway.stats.avgTtft') }}</span>
      <b class="tp-number">{{ stats.data.value.avg_ttft_ms != null ? elapsedText(stats.data.value.avg_ttft_ms) : '—' }}</b>
    </div>
    <div class="stat">
      <span class="tp-sub">{{ t('gateway.stats.p95') }}</span>
      <b class="tp-number">{{ stats.data.value.p95_duration_ms != null ? elapsedText(stats.data.value.p95_duration_ms) : '—' }}</b>
    </div>
  </div>

  <div class="filters">
    <Segmented
      v-model="statusFilter"
      :label="t('gateway.filter.status')"
      :options="[
        { value: 'all', label: t('gateway.filter.all') },
        { value: 'ok', label: t('gateway.filter.ok') },
        { value: 'error', label: t('gateway.filter.error') },
        { value: 'fallback', label: t('gateway.filter.fallback') },
      ]"
    />
    <SelectField v-if="(apps.data.value?.length ?? 0) > 1" v-model="appFilter" :label="t('gateway.column.app')" hide-label :options="appOptions" class="app-select" />
    <SelectField v-if="showOriginFilter" v-model="originFilter" :label="t('gateway.origin.label')" hide-label :options="originOptions" class="origin-select" />
    <SearchField v-model="modelQuery" :label="t('gateway.filter.model')" :placeholder="t('gateway.filter.modelPlaceholder')" class="model-search" />
    <IconButton
      v-if="requests.data.value?.length"
      icon="up2"
      :label="t('gateway.exportRequests')"
      @click="download(gatewayRequestsExportUrl(workspaceId, filters))"
    />
  </div>

  <AsyncState :query="requests" :what="t('gateway.tab.requests')">
    <EmptyState v-if="!requests.data.value?.length" icon="gate" :title="t('gateway.noRequests')" />
    <template v-else>
      <table class="tp-table">
        <thead>
          <tr>
            <th>{{ t('gateway.column.time') }}</th>
            <th>{{ t('gateway.column.app') }}</th>
            <th>{{ t('gateway.column.model') }}</th>
            <th>{{ t('gateway.column.answered') }}</th>
            <th class="col-low">Tokens</th>
            <th class="col-low">{{ t('gateway.column.took') }}</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="r in requests.data.value" :key="r.id" :class="{ 'is-link': traceLog(r.trace_id) }" @click="traceLog(r.trace_id)?.()">
            <td class="tp-sub cell-nowrap" :title="dateTimeText(r.at)">{{ stampText(r.at, now) }}</td>
            <td>
              <div>{{ r.app_name }}</div>
              <div v-if="originText(r)" class="tp-sub origin-meta">{{ originText(r) }}</div>
            </td>
            <td>
              {{ r.model }}
              <div v-if="why(r)" class="tp-sub" :class="{ 'tp-warn': failed(r) }">{{ why(r) }}</div>
            </td>
            <td><RouteSteps :steps="stepsOf(r)" /></td>
            <td class="col-low tp-sub tp-number">{{ r.tokens ? formatTokens(r.tokens.total) : t('common.unknown') }}</td>
            <td class="col-low tp-sub tp-number cell-nowrap">
              <div>{{ elapsedText(r.duration_ms) }}</div>
              <div v-if="r.first_output_ms != null" class="ttft">
                {{ t('gateway.ttft', { ms: elapsedText(r.first_output_ms) }) }}
              </div>
            </td>
          </tr>
        </tbody>
      </table>
      <div v-if="hasMore" class="more">
        <UiButton kind="link" @click="limit = Math.min(200, limit + 50)">{{ t('gateway.loadMore') }}</UiButton>
      </div>
      <p class="tp-sub note">{{ t('gateway.onlyNumbers') }}</p>
    </template>
  </AsyncState>
</template>

<style scoped>
.stats-strip {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(130px, 1fr));
  gap: 10px;
  margin: 10px 0 14px;
}

.stat {
  display: grid;
  gap: 2px;
  padding: 12px 14px;
  border: 1px solid var(--tp-border);
  border-radius: var(--tp-radius-card);
  background: var(--tp-surface);
  box-shadow: var(--tp-raised-shadow);
}

.stat b {
  font-size: 1.15rem;
  font-weight: 600;
}

.filters {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px 12px;
  margin-bottom: 10px;
}

.app-select,
.origin-select {
  min-width: 150px;
  max-width: 220px;
  margin-top: 0;
}

.origin-meta {
  font-size: 0.78rem;
  font-variant-numeric: tabular-nums;
}

.model-search {
  flex: 1;
  min-width: 160px;
  max-width: 260px;
}

.ttft {
  font-size: 0.78rem;
  color: var(--tp-text-muted);
}

.more {
  display: flex;
  justify-content: center;
  margin-top: 10px;
}

.note {
  margin-top: 12px;
}
</style>
