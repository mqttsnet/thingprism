<script setup lang="ts">
import { IconAlertTriangle, IconChevronDown, IconChevronRight, IconExternalLink, IconTableImport } from '@tabler/icons-vue'
import { NAlert, NButton, NEmpty, NRadioButton, NRadioGroup, NSelect, NSpin, NTag } from 'naive-ui'
import { computed, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'

import { useWorkspace } from '@/app/useWorkspace'
import { useAccounts } from '@/features/accounts/api'
import { platformById, usePlatforms } from '@/features/variants/api'
import PlatformBadge from '@/features/variants/components/PlatformBadge.vue'
import { formatTime } from '@/shared/lib/format'
import PageHeader from '@/shared/ui/PageHeader.vue'

import { PERIODS, useInsights } from '../api'
import DailyChart from '../components/DailyChart.vue'
import MetricImportDialog from '../components/MetricImportDialog.vue'
import MetricValue from '../components/MetricValue.vue'
import WorkMetrics from '../components/WorkMetrics.vue'
import { METRICS, sourceLabel, sumOf, type Metric } from '../metrics'

/**
 * 复盘: how publishing went, per work and per account, from what ThingPrism recorded itself; and
 * platform metrics (views, likes…) from the official APIs, imported tables or numbers typed in,
 * each labelled with its source. A metric no trusted source gave is 未接入, never estimated.
 */
const route = useRoute()
const router = useRouter()
const { workspaceId, workspace, can } = useWorkspace()
const platforms = usePlatforms(workspaceId)
const accounts = useAccounts(workspaceId)

const days = ref(PERIODS.some((p) => p.days === Number(route.query.days)) ? Number(route.query.days) : 30)
const platform = ref((route.query.platform as string) || '')
const accountId = ref((route.query.account as string) || '')

watch([days, platform, accountId], () => {
  void router.replace({
    query: {
      ...(days.value !== 30 ? { days: String(days.value) } : {}),
      ...(platform.value ? { platform: platform.value } : {}),
      ...(accountId.value ? { account: accountId.value } : {}),
    },
  })
})
watch(platform, () => {
  const account = accounts.data.value?.find((a) => a.id === accountId.value)
  if (account && platform.value && account.platform !== platform.value) accountId.value = ''
})

const filter = computed(() => ({ days: days.value, platform: platform.value || null, accountId: accountId.value || null }))
const insights = useInsights(workspaceId, filter)
const data = computed(() => insights.data.value)

const platformOptions = computed(() => [
  { label: '全部平台', value: '' },
  ...(platforms.data.value ?? []).map((p) => ({ label: p.name, value: p.id })),
])
const accountOptions = computed(() => [
  { label: '全部账号', value: '' },
  ...(accounts.data.value ?? [])
    .filter((a) => !platform.value || a.platform === platform.value)
    .map((a) => ({ label: a.name, value: a.id })),
])

const nameOf = (id: string) => platformById(platforms.data.value, id)?.name ?? id
const shortOf = (id: string) => platformById(platforms.data.value, id)?.short ?? id.slice(0, 1)

const succeeded = computed(() => {
  const t = data.value?.totals
  return t ? t.published + t.in_review + t.confirmed : 0
})
/** Of the posts that finished one way or the other: how many went out. */
const rate = computed(() => {
  const t = data.value?.totals
  if (!t) return null
  const finished = succeeded.value + t.failed
  return finished ? Math.round((succeeded.value / finished) * 100) : null
})

/** The metrics shown as columns in the tables; the rest are in a work's breakdown. */
const COLUMN_METRICS: Metric[] = ['views', 'likes', 'comments']
const columnMetrics = METRICS.filter((m) => COLUMN_METRICS.includes(m.key))
const importing = ref(false)
const expanded = ref(new Set<string>())

function toggle(key: string) {
  const next = new Set(expanded.value)
  if (!next.delete(key)) next.add(key)
  expanded.value = next
}

function jobsLink(query: Record<string, string>) {
  return { name: 'publish', params: { workspaceId: workspaceId.value }, query }
}
</script>

<template>
  <PageHeader
    title="复盘"
    :trail="[workspace?.name ?? '']"
    description="按作品和账号看发布结果和平台数据。发布结果来自 ThingPrism 自己的记录；平台数据来自官方接口、导入的表格或手填，每个数字都标明来源。"
  >
    <template #actions>
      <NButton v-if="can('operator')" secondary data-testid="metric-import-open" @click="importing = true">
        <template #icon><IconTableImport :size="16" /></template>
        导入数据
      </NButton>
    </template>
  </PageHeader>

  <div class="filters">
    <NRadioGroup v-model:value="days" size="small">
      <NRadioButton v-for="p in PERIODS" :key="p.days" :value="p.days" :label="p.label" />
    </NRadioGroup>
    <NSelect v-model:value="platform" filterable :options="platformOptions" size="small" class="select" aria-label="平台" />
    <NSelect v-model:value="accountId" :options="accountOptions" size="small" class="select" aria-label="账号" filterable />
  </div>

  <NSpin :show="insights.isFetching.value && !data">
    <template v-if="data">
      <NAlert v-if="data.truncated" type="warning" :show-icon="false" class="block">
        这段时间的发布太多，统计只包含最近的一部分。可以缩短时间范围或按平台、账号筛选。
      </NAlert>

      <div class="stats">
        <div class="stat" data-testid="insight-works">
          <span class="tp-muted">发布过的作品</span>
          <strong>{{ data.totals.works }}</strong>
          <span class="tp-muted small">共 {{ data.totals.jobs }} 条发布任务</span>
        </div>
        <div class="stat" data-testid="insight-succeeded">
          <span class="tp-muted">已发出</span>
          <strong>{{ succeeded }}</strong>
          <span class="tp-muted small">平台确认 {{ data.totals.published }} · 送审中 {{ data.totals.in_review }} · 人工确认 {{ data.totals.confirmed }}</span>
        </div>
        <div class="stat">
          <span class="tp-muted">成功率</span>
          <strong>{{ rate === null ? '—' : `${rate}%` }}</strong>
          <span class="tp-muted small">已发出 ÷（已发出 + 失败）</span>
        </div>
        <RouterLink class="stat link" :to="jobsLink({})" data-testid="insight-attention">
          <span class="tp-muted">需要处理</span>
          <strong :class="{ warn: data.totals.attention }">{{ data.totals.attention }}</strong>
          <span class="tp-muted small">失败 {{ data.totals.failed }} · 排队与定时 {{ data.totals.pending }}</span>
        </RouterLink>
      </div>

      <DailyChart :days="days" :counts="data.daily" :platform-name="nameOf" class="block" />

      <div class="split">
        <section class="card" data-testid="insight-problems">
          <h2>出了什么问题</h2>
          <p v-if="!data.problems.length" class="tp-muted">这段时间没有失败、平台验证或需要人工的情况。</p>
          <ul v-else class="problems">
            <li v-for="p in data.problems" :key="p.outcome" data-testid="insight-problem">
              <div class="problem-head">
                <IconAlertTriangle :size="16" class="problem-icon" />
                <strong>{{ p.label }}</strong>
                <span>{{ p.count }} 次</span>
                <span class="tp-muted small">涉及 {{ p.accounts }} 个账号</span>
              </div>
              <p class="tp-muted small">{{ p.hint }}</p>
            </li>
          </ul>
        </section>

        <section class="card" data-testid="insight-metrics">
          <h2>平台数据</h2>
          <ul class="metrics">
            <li v-for="m in METRICS" :key="m.key" data-testid="insight-metric" :data-metric="m.key">
              <span>{{ m.label }}</span>
              <MetricValue :sum="sumOf(data.metrics, m.key)" />
              <span class="tp-muted small sample">
                <template v-if="sumOf(data.metrics, m.key)?.posts">
                  {{ sumOf(data.metrics, m.key)!.posts }}/{{ data.metric_posts }} 条 ·
                  {{ sourceLabel(sumOf(data.metrics, m.key)!.sources, sumOf(data.metrics, m.key)!.latest_at) }}
                </template>
              </span>
            </li>
          </ul>
          <p class="tp-muted small">
            每条帖子取最近一次的数值相加，「n/{{ data.metric_posts }} 条」是这段时间已发出的帖子里有数据的条数；没有数据的帖子不计入，也不当作 0。
            数据来自官方接口（YouTube、Bluesky 自动读取）、导入的表格或手填。ThingPrism 不抓取平台页面。
          </p>
        </section>
      </div>

      <section class="card block">
        <h2>作品</h2>
        <NEmpty v-if="!data.works.length" description="这段时间没有发布" />
        <div v-else class="tp-table-scroll">
          <table class="table">
            <thead>
              <tr>
                <th>作品</th>
                <th>平台</th>
                <th class="num">账号</th>
                <th class="num">任务</th>
                <th class="num">已发出</th>
                <th class="num">失败</th>
                <th class="num">待处理</th>
                <th v-for="m in columnMetrics" :key="m.key" class="num">{{ m.label }}</th>
                <th>最近</th>
              </tr>
            </thead>
            <tbody>
              <template v-for="w in data.works" :key="w.work_id ?? w.title">
                <tr data-testid="insight-work">
                  <td class="title">
                    <button
                      v-if="w.variants.length"
                      type="button"
                      class="toggle"
                      :aria-expanded="expanded.has(w.work_id ?? w.title)"
                      :aria-label="`${w.title || '未命名作品'}的平台数据明细`"
                      data-testid="insight-work-toggle"
                      @click="toggle(w.work_id ?? w.title)"
                    >
                      <IconChevronDown v-if="expanded.has(w.work_id ?? w.title)" :size="14" />
                      <IconChevronRight v-else :size="14" />
                    </button>
                    <RouterLink v-if="w.work_id" :to="{ name: 'work', params: { workspaceId, workId: w.work_id } }">{{ w.title || '未命名作品' }}</RouterLink>
                    <span v-else class="tp-muted">{{ w.title || '未命名作品' }}（已删除）</span>
                  </td>
                  <td>
                    <span class="badges"><PlatformBadge v-for="p in w.platforms" :key="p" :short="shortOf(p)" :name="nameOf(p)" size="small" /></span>
                  </td>
                  <td class="num">{{ w.accounts }}</td>
                  <td class="num">{{ w.jobs }}</td>
                  <td class="num">{{ w.succeeded }}</td>
                  <td class="num" :class="{ bad: w.failed }">{{ w.failed }}</td>
                  <td class="num" :class="{ warn: w.attention }">{{ w.attention + w.pending }}</td>
                  <td v-for="m in columnMetrics" :key="m.key" class="num" :data-metric="m.key"><MetricValue :sum="sumOf(w.metrics, m.key)" /></td>
                  <td class="tp-muted when">{{ formatTime(w.last_at) }}</td>
                </tr>
                <tr v-if="expanded.has(w.work_id ?? w.title)" class="detail">
                  <td :colspan="8 + columnMetrics.length"><WorkMetrics :work="w" :workspace-id="workspaceId" /></td>
                </tr>
              </template>
            </tbody>
          </table>
        </div>
      </section>

      <section class="card block">
        <h2>账号</h2>
        <NEmpty v-if="!data.accounts.length" description="还没有平台账号" />
        <div v-else class="tp-table-scroll">
          <table class="table">
            <thead>
              <tr>
                <th>账号</th>
                <th>状态</th>
                <th class="num">任务</th>
                <th class="num">已发出</th>
                <th class="num">失败</th>
                <th v-for="m in columnMetrics" :key="m.key" class="num">{{ m.label }}</th>
                <th>最近发出</th>
                <th>最近的问题</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="a in data.accounts" :key="a.account_id" data-testid="insight-account" :class="{ idle: !a.jobs }">
                <td>
                  <PlatformBadge :short="shortOf(a.platform)" :name="`${nameOf(a.platform)} · ${a.name}`" size="small" />
                </td>
                <td>
                  <NTag size="small" round :type="a.paused ? 'warning' : 'default'">{{ a.paused ? '已暂停' : a.status_label }}</NTag>
                </td>
                <td class="num">{{ a.jobs }}</td>
                <td class="num">{{ a.succeeded }}</td>
                <td class="num" :class="{ bad: a.failed }">{{ a.failed }}</td>
                <td v-for="m in columnMetrics" :key="m.key" class="num" :data-metric="m.key"><MetricValue :sum="sumOf(a.metrics, m.key)" /></td>
                <td class="tp-muted when">{{ a.last_published_at ? formatTime(a.last_published_at) : '—' }}</td>
                <td class="problem">
                  <template v-if="a.last_problem">
                    <span class="problem-text">{{ a.last_problem }}</span>
                    <span class="tp-muted small"> · {{ formatTime(a.last_problem_at!) }}</span>
                    <RouterLink :to="jobsLink({ view: 'all', account: a.account_id })" class="more" :aria-label="`查看${a.name}的发布任务`">
                      <IconExternalLink :size="14" />
                    </RouterLink>
                  </template>
                  <span v-else class="tp-muted">—</span>
                </td>
              </tr>
            </tbody>
          </table>
        </div>
      </section>
    </template>
    <div v-else-if="insights.isError.value" class="block">
      <NAlert type="error" :show-icon="false">
        统计没有加载出来。
        <NButton text type="primary" @click="insights.refetch()">重试</NButton>
      </NAlert>
    </div>
  </NSpin>

  <MetricImportDialog v-model:show="importing" :workspace-id="workspaceId" />
</template>

<style scoped>
.filters {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
  margin-bottom: 14px;
}

.select {
  width: 160px;
}

.block {
  margin-bottom: 16px;
}

.stats {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(180px, 1fr));
  gap: 12px;
  margin-bottom: 16px;
}

.stat {
  display: grid;
  align-content: start;
  gap: 2px;
  padding: 12px 14px;
  border: 1px solid var(--tp-border);
  border-radius: var(--tp-radius);
  background: var(--tp-surface);
  color: inherit;
  font-size: 13px;
  text-decoration: none;
}

.stat.link:hover {
  border-color: var(--tp-secondary);
}

.stat strong {
  font-size: 22px;
  font-variant-numeric: tabular-nums;
}

.warn {
  color: var(--tp-warning);
}

.bad {
  color: var(--tp-error);
}

.small {
  font-size: 12px;
}

.split {
  display: grid;
  grid-template-columns: 2fr 1fr;
  gap: 12px;
  margin-bottom: 16px;
}

@media (max-width: 900px) {
  .split {
    grid-template-columns: 1fr;
  }
}

.card {
  padding: 14px 16px;
  border: 1px solid var(--tp-border);
  border-radius: var(--tp-radius);
  background: var(--tp-surface);
}

h2 {
  margin: 0 0 10px;
  font-size: 15px;
}

.card p {
  margin: 0 0 6px;
}

.problems {
  display: grid;
  gap: 10px;
  margin: 0;
  padding: 0;
  list-style: none;
}

.problem-head {
  display: flex;
  align-items: center;
  gap: 8px;
}

.problem-icon {
  color: var(--tp-warning);
}

.problems p {
  margin: 2px 0 0 24px;
}

.table {
  width: 100%;
  border-collapse: collapse;
  font-size: 13px;
}

.table th {
  padding: 6px 8px;
  border-bottom: 1px solid var(--tp-border);
  color: var(--tp-text-muted);
  font-weight: 500;
  text-align: left;
  white-space: nowrap;
}

.table td {
  padding: 8px;
  border-bottom: 1px solid var(--tp-border);
  vertical-align: middle;
}

.table tr:last-child td {
  border-bottom: none;
}

.num {
  text-align: right;
  font-variant-numeric: tabular-nums;
}

.table th.num {
  text-align: right;
}

.when {
  white-space: nowrap;
}

/* Text columns keep room to read when the numbers around them push the table wide. */
.title {
  min-width: 10em;
}

.problem {
  min-width: 16em;
}

.badges {
  display: inline-flex;
  align-items: center;
  gap: 6px;
}

.idle td {
  color: var(--tp-text-muted);
}

.problem-text {
  word-break: break-all;
}

.metrics {
  display: grid;
  gap: 6px;
  margin: 0 0 10px;
  padding: 0;
  list-style: none;
  font-size: 13px;
}

.metrics li {
  display: grid;
  grid-template-columns: 5em auto 1fr;
  align-items: baseline;
  gap: 8px;
}

.metrics .sample {
  text-align: right;
}

.toggle {
  margin: 0 4px 0 -4px;
  padding: 0;
  border: none;
  background: none;
  color: var(--tp-text-muted);
  cursor: pointer;
  vertical-align: middle;
}

.detail td {
  padding: 4px 8px 10px;
  background: var(--tp-page);
}

.more {
  margin-left: 4px;
  color: var(--tp-text-muted);
  vertical-align: middle;
}
</style>
