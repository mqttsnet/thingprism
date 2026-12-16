<script setup lang="ts">
import { IconCalendarEvent, IconPlayerPause, IconPlus, IconSearch } from '@tabler/icons-vue'
import { NBadge, NButton, NCard, NEmpty, NInput, NSelect, NSpin, NTab, NTabs, useDialog, useMessage } from 'naive-ui'
import { computed, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import { useRoute, useRouter } from 'vue-router'

import { useWorkspace } from '@/app/useWorkspace'
import { useAccounts } from '@/features/accounts/api'
import { platformById, usePlatforms } from '@/features/variants/api'
import { errorText } from '@/shared/api/client'
import { formatDateTime } from '@/shared/lib/format'
import PageHeader from '@/shared/ui/PageHeader.vue'

import {
  pausePlatform,
  STATUS_VIEWS,
  useJobs,
  usePlatformPauses,
  useRefreshJobs,
  useSummary,
  type JobCounts,
  type StatusView,
} from '../api'
import JobDrawer from '../components/JobDrawer.vue'
import JobRow from '../components/JobRow.vue'
import PlatformPauses from '../components/PlatformPauses.vue'
import PublishDialog from '../components/PublishDialog.vue'

/** Every publish job: what needs a person first, then what is queued, published and stopped. */
const route = useRoute()
const router = useRouter()
const { workspaceId, workspace, can, allowed } = useWorkspace()
const { t } = useI18n()
const message = useMessage()
const dialog = useDialog()
const refresh = useRefreshJobs()
const platforms = usePlatforms(workspaceId)
const accounts = useAccounts(workspaceId)
const summary = useSummary(workspaceId)
const pauses = usePlatformPauses(workspaceId)

const view = ref<StatusView>((route.query.view as StatusView) || 'attention')
const platform = ref((route.query.platform as string) || '')
const accountId = ref((route.query.account as string) || '')
const q = ref('')
const limit = ref(50)
const opened = ref<string | null>((route.query.job as string) || null)
const publishing = ref(false)

watch([view, platform, accountId, opened], () => {
  limit.value = 50
  void router.replace({
    query: {
      ...(view.value !== 'attention' ? { view: view.value } : {}),
      ...(platform.value ? { platform: platform.value } : {}),
      ...(accountId.value ? { account: accountId.value } : {}),
      ...(opened.value ? { job: opened.value } : {}),
    },
  })
})

const filter = computed(() => ({
  view: view.value,
  platform: platform.value || null,
  accountId: accountId.value || null,
  q: q.value,
  order: view.value === 'active' ? ('upcoming' as const) : ('recent' as const),
  limit: limit.value,
}))
const jobs = useJobs(workspaceId, filter)
const items = computed(() => jobs.data.value?.items ?? [])
const total = computed(() => jobs.data.value?.total ?? 0)

function countOf(key: StatusView): number | null {
  const c: JobCounts | undefined = summary.data.value?.counts
  if (!c) return null
  if (key === 'attention') return summary.data.value?.attention ?? 0
  if (key === 'active') return c.queued + c.scheduled + c.running
  return null
}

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

/** An admin pauses the platform picked in the filter (its page changed, it is down…). */
const canPause = computed(
  () => !!platform.value && allowed('publishing.queues') && !(pauses.data.value ?? []).some((p) => p.platform === platform.value),
)
function pauseSelected() {
  const id = platform.value
  const name = platformById(platforms.data.value, id)?.name ?? id
  dialog.warning({
    title: t('publishing.pauses.pauseTitle', { platform: name }),
    content: t('publishing.pauses.pauseText'),
    positiveText: t('publishing.pauses.pause'),
    negativeText: t('publishing.pauses.cancel'),
    onPositiveClick: async () => {
      try {
        await pausePlatform(workspaceId.value, id)
        message.success(t('publishing.pauses.paused', { platform: name }))
      } catch (error) {
        message.error(errorText(error, t('publishing.pauses.failed')))
      } finally {
        await refresh()
      }
    },
  })
}

const EMPTY: Record<StatusView, string> = {
  attention: '没有需要处理的发布',
  active: '没有排队或定时的发布',
  done: '还没有发布成功的内容',
  stopped: '没有失败或取消的发布',
  all: '还没有发布过',
}
</script>

<template>
  <PageHeader
    title="发布任务"
    :trail="[workspace?.name ?? '', '分发']"
    description="平台稿发到各个账号的每一次发布。需要人看一眼的排在最前面。"
  >
    <template #actions>
      <RouterLink :to="{ name: 'publish-calendar', params: { workspaceId } }">
        <NButton secondary>
          <template #icon><IconCalendarEvent :size="16" /></template>
          排期日历
        </NButton>
      </RouterLink>
      <NButton v-if="can('operator')" type="primary" data-testid="new-publish" @click="publishing = true">
        <template #icon><IconPlus :size="16" /></template>
        发布
      </NButton>
    </template>
  </PageHeader>

  <PlatformPauses />

  <div v-if="summary.data.value" class="stats">
    <div class="stat">
      <span class="tp-muted">需要处理</span>
      <strong :class="{ warn: summary.data.value.attention }" data-testid="stat-attention">{{ summary.data.value.attention }}</strong>
    </div>
    <div class="stat">
      <span class="tp-muted">排队中</span>
      <strong>{{ summary.data.value.counts.queued + summary.data.value.counts.running }}</strong>
    </div>
    <div class="stat">
      <span class="tp-muted">定时</span>
      <strong>{{ summary.data.value.counts.scheduled }}</strong>
      <span v-if="summary.data.value.next_scheduled_at" class="tp-muted small">下一条 {{ formatDateTime(summary.data.value.next_scheduled_at) }}</span>
    </div>
    <div class="stat">
      <span class="tp-muted">今天已发布</span>
      <strong>{{ summary.data.value.today_succeeded }}</strong>
    </div>
  </div>

  <NCard size="small" class="filters">
    <NTabs v-model:value="view" type="line" size="small" :tabs-padding="4">
      <NTab v-for="v in STATUS_VIEWS" :key="v.key" :name="v.key">
        <NBadge v-if="countOf(v.key)" :value="countOf(v.key)!" :type="v.key === 'attention' ? 'warning' : 'info'" :offset="[10, -2]">
          {{ v.label }}
        </NBadge>
        <template v-else>{{ v.label }}</template>
      </NTab>
    </NTabs>
    <div class="bar">
      <NSelect v-model:value="platform" filterable :options="platformOptions" size="small" class="select" />
      <NSelect v-model:value="accountId" :options="accountOptions" size="small" class="select" filterable />
      <NButton v-if="canPause" size="small" quaternary data-testid="pause-platform" @click="pauseSelected">
        <template #icon><IconPlayerPause :size="14" /></template>
        {{ t('publishing.pauses.pause') }}
      </NButton>
      <NInput v-model:value="q" size="small" clearable placeholder="搜索标题、作品或账号" class="search">
        <template #prefix><IconSearch :size="16" /></template>
      </NInput>
    </div>
  </NCard>

  <NSpin :show="jobs.isPending.value">
    <NEmpty v-if="jobs.isSuccess.value && !items.length" :description="EMPTY[view]" class="empty">
      <template v-if="view === 'all' || view === 'active'" #extra>
        <p class="tp-muted hint">在平台稿编辑器里点「发布」，或者点右上角的「发布」选择平台稿和账号。</p>
      </template>
    </NEmpty>
    <div v-else class="list">
      <JobRow
        v-for="job in items"
        :key="job.id"
        :job="job"
        :workspace-id="workspaceId"
        :platform-name="platformById(platforms.data.value, job.platform)?.name ?? job.platform"
        :platform-short="platformById(platforms.data.value, job.platform)?.short ?? '?'"
        @open="opened = job.id"
      />
      <NButton v-if="items.length < total" block quaternary @click="limit += 50">再显示 50 条（共 {{ total }} 条）</NButton>
    </div>
  </NSpin>

  <JobDrawer :job-id="opened" @close="opened = null" />
  <PublishDialog v-model:show="publishing" :workspace-id="workspaceId" @published="view = 'active'" />
</template>

<style scoped>
.stats {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(160px, 1fr));
  gap: 12px;
  margin-bottom: 16px;
}

.stat {
  display: grid;
  gap: 2px;
  padding: 12px 14px;
  border: 1px solid var(--tp-border);
  border-radius: var(--tp-radius);
  background: var(--tp-surface);
  font-size: 13px;
}

.stat strong {
  font-size: 22px;
}

.stat strong.warn {
  color: var(--tp-warning);
}

.small {
  font-size: 12px;
}

.filters {
  margin-bottom: 12px;
}

.bar {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  margin-top: 10px;
}

.select {
  width: 160px;
}

.search {
  width: 220px;
  margin-left: auto;
}

.empty {
  margin-top: 48px;
}

.hint {
  max-width: 420px;
  margin: 0 auto;
  font-size: 13px;
}

.list {
  display: grid;
  gap: 8px;
}
</style>
