<script setup lang="ts">
import { IconListCheck, IconPlus } from '@tabler/icons-vue'
import { NButton, NCalendar, NSpin } from 'naive-ui'
import { computed, ref } from 'vue'

import { useWorkspace } from '@/app/useWorkspace'
import PageHeader from '@/shared/ui/PageHeader.vue'

import { useJobs, type Job } from '../api'
import JobDrawer from '../components/JobDrawer.vue'
import PublishDialog from '../components/PublishDialog.vue'

/** A month of publishing: what is planned and what went out, day by day. */
const { workspaceId, workspace, can } = useWorkspace()
const today = new Date()
const month = ref({ year: today.getFullYear(), month: today.getMonth() + 1 })
const selected = ref<number>(today.getTime())
const opened = ref<string | null>(null)
const publishing = ref(false)

const range = computed(() => {
  // The calendar shows parts of the weeks around the month too.
  const since = new Date(month.value.year, month.value.month - 1, 1)
  since.setDate(since.getDate() - 7)
  const until = new Date(month.value.year, month.value.month, 1)
  until.setDate(until.getDate() + 14)
  return { since: since.toISOString(), until: until.toISOString() }
})
const jobs = useJobs(
  workspaceId,
  computed(() => ({ view: 'all' as const, since: range.value.since, until: range.value.until, order: 'upcoming' as const, limit: 500 })),
)

function dayKey(d: Date) {
  return `${d.getFullYear()}-${d.getMonth() + 1}-${d.getDate()}`
}

function plannedAt(job: Job): Date {
  return new Date(job.scheduled_at ?? job.finished_at ?? job.created_at)
}

const byDay = computed(() => {
  const map = new Map<string, Job[]>()
  for (const job of jobs.data.value?.items ?? []) {
    if (job.status === 'cancelled') continue
    const key = dayKey(plannedAt(job))
    map.set(key, [...(map.get(key) ?? []), job])
  }
  return map
})

function jobsOn(year: number, monthNo: number, date: number): Job[] {
  return byDay.value.get(`${year}-${monthNo}-${date}`) ?? []
}

const time = new Intl.DateTimeFormat('zh-CN', { hour: '2-digit', minute: '2-digit' })
const selectedJobs = computed(() => {
  const d = new Date(selected.value)
  return jobsOn(d.getFullYear(), d.getMonth() + 1, d.getDate())
})
const selectedLabel = computed(() => new Intl.DateTimeFormat('zh-CN', { month: 'long', day: 'numeric', weekday: 'short' }).format(selected.value))
</script>

<template>
  <PageHeader title="排期日历" :trail="[workspace?.name ?? '', '分发']" description="按天查看定时发布和已经发出的内容。点一条查看详情或改时间。">
    <template #actions>
      <RouterLink :to="{ name: 'publish', params: { workspaceId } }">
        <NButton secondary>
          <template #icon><IconListCheck :size="16" /></template>
          发布任务
        </NButton>
      </RouterLink>
      <NButton v-if="can('operator')" type="primary" @click="publishing = true">
        <template #icon><IconPlus :size="16" /></template>
        发布
      </NButton>
    </template>
  </PageHeader>

  <div class="layout">
    <NSpin :show="jobs.isFetching.value && !jobs.data.value" class="calendar">
      <NCalendar
        v-model:value="selected"
        @panel-change="(p: { year: number; month: number }) => (month = p)"
      >
        <template #default="{ year, month: m, date }">
          <div class="day">
            <button
              v-for="job in jobsOn(year, m, date).slice(0, 3)"
              :key="job.id"
              type="button"
              class="chip"
              :class="job.status"
              data-testid="calendar-job"
              @click.stop="opened = job.id"
            >
              {{ time.format(plannedAt(job)) }} {{ job.account_name }}
            </button>
            <span v-if="jobsOn(year, m, date).length > 3" class="more tp-muted">还有 {{ jobsOn(year, m, date).length - 3 }} 条</span>
          </div>
        </template>
      </NCalendar>
    </NSpin>

    <aside class="side">
      <h3>{{ selectedLabel }}</h3>
      <p v-if="!selectedJobs.length" class="tp-muted small">这天没有发布</p>
      <button v-for="job in selectedJobs" :key="job.id" type="button" class="item" @click="opened = job.id">
        <span class="tp-muted small">{{ time.format(plannedAt(job)) }} · {{ job.status_label }}</span>
        <strong>{{ job.title || job.work_title }}</strong>
        <span class="tp-muted small">{{ job.account_name }}</span>
      </button>
    </aside>
  </div>

  <JobDrawer :job-id="opened" @close="opened = null" />
  <PublishDialog v-model:show="publishing" :workspace-id="workspaceId" />
</template>

<style scoped>
.layout {
  display: grid;
  grid-template-columns: minmax(0, 1fr) 260px;
  gap: 16px;
}

@media (max-width: 1100px) {
  .layout {
    grid-template-columns: 1fr;
  }
}

.calendar {
  padding: 12px;
  border: 1px solid var(--tp-border);
  border-radius: var(--tp-radius);
  background: var(--tp-surface);
}

.day {
  display: grid;
  gap: 2px;
  margin-top: 2px;
}

.chip {
  overflow: hidden;
  padding: 1px 4px;
  border: 0;
  border-radius: 3px;
  background: var(--tp-info-soft);
  color: var(--tp-text);
  font: inherit;
  font-size: 11px;
  text-align: left;
  text-overflow: ellipsis;
  white-space: nowrap;
  cursor: pointer;
}

.chip.succeeded {
  background: var(--tp-success-soft);
}

.chip.awaiting_confirmation,
.chip.failed {
  background: var(--tp-warning-soft);
}

.more {
  font-size: 11px;
}

.side {
  display: grid;
  align-content: start;
  gap: 8px;
}

.side h3 {
  margin: 0;
  font-size: 15px;
}

.item {
  display: grid;
  gap: 2px;
  padding: 8px 10px;
  border: 1px solid var(--tp-border);
  border-radius: var(--tp-radius);
  background: var(--tp-surface);
  color: inherit;
  font: inherit;
  font-size: 13px;
  text-align: left;
  cursor: pointer;
}

.item:hover {
  border-color: var(--tp-primary);
}

.small {
  font-size: 12px;
}

/* Phones: a compact month, as in iOS Calendar. Each day shows a dot per publish; the list under the
   month shows the selected day. */
@media (max-width: 760px) {
  .calendar {
    padding: 8px 4px;
  }

  .calendar :deep(.n-calendar) {
    height: auto;
  }

  .calendar :deep(.n-calendar-dates) {
    flex: none;
    grid-template-rows: none;
    grid-auto-rows: minmax(48px, auto);
  }

  .calendar :deep(.n-calendar-cell) {
    height: auto;
    padding: 4px 2px;
  }

  .calendar :deep(.n-calendar-date) {
    flex-direction: column-reverse;
    align-items: center;
    gap: 2px;
  }

  .calendar :deep(.n-calendar-date__day) {
    margin: 0;
    font-size: 10px;
  }

  .day {
    display: flex;
    flex-wrap: wrap;
    justify-content: center;
    gap: 3px;
    margin-top: 4px;
  }

  .chip {
    width: 6px;
    height: 6px;
    padding: 0;
    border-radius: 50%;
    background: var(--tp-info);
    font-size: 0;
  }

  .chip.succeeded {
    background: var(--tp-success);
  }

  .chip.awaiting_confirmation,
  .chip.failed {
    background: var(--tp-warning);
  }

  .more {
    display: none;
  }
}
</style>
