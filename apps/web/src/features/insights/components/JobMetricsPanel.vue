<script setup lang="ts">
import { IconRefresh } from '@tabler/icons-vue'
import { NAlert, NButton, NDatePicker, NInputNumber, useMessage } from 'naive-ui'
import { computed, reactive, ref } from 'vue'

import { errorText } from '@/shared/api/client'
import { formatDateTime } from '@/shared/lib/format'

import {
  enterMetrics,
  formatCount,
  METRIC_LABELS,
  METRICS,
  NOT_CONNECTED,
  refreshMetrics,
  SOURCE_LABELS,
  sourceLabel,
  useJobMetrics,
  useRefreshMetrics,
  type Metric,
  type MetricValues,
} from '../metrics'

/**
 * 平台数据 of one published post: the latest value of each metric with its source and time,
 * reading it from the platform's official API now, and typing values in by hand.
 */
const props = defineProps<{ workspaceId: string; jobId: string }>()
const message = useMessage()
const query = useJobMetrics(
  () => props.workspaceId,
  () => props.jobId,
)
const data = computed(() => query.data.value)
const refreshAll = useRefreshMetrics()

const latest = computed(() => new Map((data.value?.latest ?? []).map((p) => [p.metric, p])))
const refreshing = ref(false)
const entering = ref(false)
const saving = ref(false)
const form = reactive<Record<Metric, number | null>>({ views: null, likes: null, comments: null, shares: null, saves: null })
const observedAt = ref<number | null>(null)

async function refresh() {
  refreshing.value = true
  try {
    await refreshMetrics(props.workspaceId, props.jobId)
    await refreshAll()
    message.success('已从平台更新')
  } catch (error) {
    message.error(errorText(error, '没有更新成功'))
    await query.refetch()
  } finally {
    refreshing.value = false
  }
}

function openForm() {
  for (const m of METRICS) form[m.key] = null
  observedAt.value = null
  entering.value = true
}

const filled = computed(() => METRICS.some((m) => form[m.key] !== null))

async function save() {
  const values: MetricValues = {}
  for (const m of METRICS) if (form[m.key] !== null) values[m.key] = form[m.key]
  saving.value = true
  try {
    await enterMetrics(props.workspaceId, props.jobId, values, observedAt.value ? new Date(observedAt.value).toISOString() : null)
    entering.value = false
    await refreshAll()
    message.success('已记下，标为「手填」')
  } catch (error) {
    message.error(errorText(error, '没有保存成功'))
  } finally {
    saving.value = false
  }
}
</script>

<template>
  <section class="section" data-testid="job-metrics">
    <div class="head">
      <h3>平台数据</h3>
      <template v-if="data?.can_edit">
        <NButton v-if="data.can_refresh" size="small" secondary :loading="refreshing" data-testid="job-metrics-refresh" @click="refresh">
          <template #icon><IconRefresh :size="14" /></template>
          从平台更新
        </NButton>
        <NButton size="small" quaternary data-testid="job-metrics-enter" @click="openForm">手填</NButton>
      </template>
    </div>

    <template v-if="data">
      <ul class="list">
        <li v-for="m in METRICS" :key="m.key" data-testid="job-metric" :data-metric="m.key">
          <span class="tp-muted">{{ m.label }}</span>
          <template v-if="latest.get(m.key)">
            <strong :title="latest.get(m.key)!.value.toLocaleString('zh-CN')">{{ formatCount(latest.get(m.key)!.value) }}</strong>
            <span class="tp-muted small source" data-testid="job-metric-source">{{ sourceLabel([latest.get(m.key)!.source], latest.get(m.key)!.observed_at) }}</span>
          </template>
          <span v-else class="tp-muted small missing">{{ NOT_CONNECTED }}</span>
        </li>
      </ul>

      <NAlert v-if="data.last_error" type="warning" :show-icon="false" class="notice">最近一次读取没有成功：{{ data.last_error }}</NAlert>
      <p class="tp-muted small">
        <template v-if="data.reads.length && data.can_refresh">
          官方接口提供{{ data.reads.map((m) => METRIC_LABELS[m]).join('、') }}，在发布后 1 小时、1 天、3 天、7 天和 30 天自动读取<template v-if="data.next_pull_at">，下次 {{ formatDateTime(data.next_pull_at) }}</template><template v-else>，已读完</template>。
        </template>
        <template v-else-if="data.reads.length">这条发布没有记下平台上的帖子 ID，无法从官方接口读取。</template>
        <template v-else>这个平台没有接入官方数据接口：可以在「复盘」导入平台导出的表格，或在这里手填。</template>
        ThingPrism 不抓取平台页面。
      </p>

      <div v-if="entering" class="form" data-testid="job-metrics-form">
        <label v-for="m in METRICS" :key="m.key">
          <span class="small">{{ m.label }}</span>
          <NInputNumber v-model:value="form[m.key]" :min="0" :precision="0" :show-button="false" size="small" placeholder="不填" :data-testid="`job-metrics-input-${m.key}`" />
        </label>
        <label class="wide">
          <span class="small">数据时间（不填表示现在）</span>
          <NDatePicker v-model:value="observedAt" type="datetime" size="small" clearable :is-date-disabled="(ts: number) => ts > Date.now()" />
        </label>
        <div class="form-actions">
          <NButton size="small" @click="entering = false">取消</NButton>
          <NButton size="small" type="primary" :disabled="!filled" :loading="saving" data-testid="job-metrics-save" @click="save">保存</NButton>
        </div>
      </div>

      <details v-if="data.history.length" class="history">
        <summary class="small">记录（{{ data.history.length }} 条）</summary>
        <div class="tp-table-scroll">
          <table>
            <tbody>
              <tr v-for="(h, i) in data.history" :key="i">
                <td class="tp-muted">{{ formatDateTime(h.observed_at) }}</td>
                <td>{{ METRIC_LABELS[h.metric] }}</td>
                <td class="num">{{ h.value.toLocaleString('zh-CN') }}</td>
                <td class="tp-muted">{{ SOURCE_LABELS[h.source] }}<template v-if="h.actor_name"> · {{ h.actor_name }}</template></td>
              </tr>
            </tbody>
          </table>
        </div>
      </details>
    </template>
  </section>
</template>

<style scoped>
.section {
  margin-top: 20px;
}

.head {
  display: flex;
  align-items: center;
  gap: 8px;
  margin-bottom: 8px;
}

h3 {
  margin: 0 auto 0 0;
  font-size: 14px;
}

.list {
  display: grid;
  margin: 0 0 8px;
  padding: 0;
  border: 1px solid var(--tp-border);
  border-radius: var(--tp-radius);
  list-style: none;
  font-size: 13px;
}

.list li {
  display: grid;
  grid-template-columns: 6em 1fr auto;
  align-items: baseline;
  gap: 8px;
  padding: 6px 10px;
}

.list li + li {
  border-top: 1px solid var(--tp-border);
}

.list strong {
  font-size: 15px;
  font-variant-numeric: tabular-nums;
}

.list .source,
.list .missing {
  grid-column: 3;
  text-align: right;
  white-space: nowrap;
}

.small {
  font-size: 12px;
}

.notice {
  margin-bottom: 8px;
  font-size: 12px;
}

p {
  margin: 0 0 8px;
}

.form {
  display: grid;
  grid-template-columns: repeat(5, minmax(0, 1fr));
  gap: 8px;
  margin-bottom: 8px;
  padding: 10px;
  border-radius: var(--tp-radius);
  background: var(--tp-page);
}

.form label {
  display: grid;
  gap: 4px;
}

.form .wide {
  grid-column: 1 / 4;
}

.form-actions {
  display: flex;
  grid-column: 4 / 6;
  align-items: end;
  justify-content: flex-end;
  gap: 6px;
}

.history table {
  width: 100%;
  margin-top: 6px;
  border-collapse: collapse;
  font-size: 12px;
}

.history td {
  padding: 3px 6px;
  border-bottom: 1px solid var(--tp-border);
}

.history .num {
  text-align: right;
  font-variant-numeric: tabular-nums;
}
</style>
