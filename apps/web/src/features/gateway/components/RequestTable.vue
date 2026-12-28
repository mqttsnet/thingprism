<script setup lang="ts">
import { useAccounts } from '@/features/accounts/api'
import { traceLog } from '@/shared/api/attempt'
import { reasonText } from '@/shared/i18n/reasons'
import { t } from '@/shared/i18n/text'
import { formatTokens } from '@/shared/lib/format'
import { dateTimeText, elapsedText, stampText } from '@/shared/lib/time'
import AsyncState from '@/shared/ui/AsyncState.vue'
import EmptyState from '@/shared/ui/EmptyState.vue'

import { useGatewayRequests, type GatewayRequest } from '../api'
import RouteSteps from './RouteSteps.vue'

/** 请求记录: when, who, which model, whose key answered. Never what was said. */
defineProps<{ now: Date }>()
const requests = useGatewayRequests()
const accounts = useAccounts()

/** Two keys of one vendor look the same; their names tell them apart. */
const stepsOf = (r: GatewayRequest) => r.route.map((step) => ({ ...step, name: accounts.byId.value.get(step.account_id ?? '')?.name }))

const FAILED_FROM = 400
const failed = (r: GatewayRequest) => r.status >= FAILED_FROM
const why = (r: GatewayRequest) => reasonText(r.note) || (failed(r) ? t('gateway.requestFailed', { status: r.status }) : '')
</script>

<template>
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
            <td>{{ r.app_name }}</td>
            <td>
              {{ r.model }}
              <div v-if="why(r)" class="tp-sub" :class="{ 'tp-warn': failed(r) }">{{ why(r) }}</div>
            </td>
            <td><RouteSteps :steps="stepsOf(r)" /></td>
            <td class="col-low tp-sub tp-number">{{ r.tokens ? formatTokens(r.tokens.total) : t('common.unknown') }}</td>
            <td class="col-low tp-sub tp-number cell-nowrap">{{ elapsedText(r.duration_ms) }}</td>
          </tr>
        </tbody>
      </table>
      <p class="tp-sub note">{{ t('gateway.onlyNumbers') }}</p>
    </template>
  </AsyncState>
</template>

<style scoped>
.note {
  margin-top: 12px;
}
</style>
