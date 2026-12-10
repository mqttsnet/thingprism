<script setup lang="ts">
import { IconCalendarEvent } from '@tabler/icons-vue'
import { NEmpty, NSkeleton } from 'naive-ui'
import { computed } from 'vue'

import { useWorkspace } from '@/app/useWorkspace'
import PlatformBadge from '@/features/variants/components/PlatformBadge.vue'
import { platformById, usePlatforms } from '@/features/variants/api'

import { useJobs, useSummary, type Job } from '../api'
import { dayLabel, timeLabel } from '../upcoming'

/** Home panel: the next posts in the queue, by day, so a member sees what goes out and through which account. */
const { workspaceId } = useWorkspace()
const summary = useSummary(workspaceId)
const platforms = usePlatforms(workspaceId)
const upcoming = useJobs(workspaceId, { view: 'active', order: 'upcoming', limit: 8 })

const groups = computed(() => {
  const out: { label: string; jobs: Job[] }[] = []
  for (const job of upcoming.data.value?.items ?? []) {
    const label = dayLabel(job)
    const last = out.at(-1)
    if (last?.label === label) last.jobs.push(job)
    else out.push({ label, jobs: [job] })
  }
  return out
})
</script>

<template>
  <div class="upcoming" data-testid="publish-upcoming">
    <NSkeleton v-if="upcoming.isPending.value" text :repeat="3" />
    <NEmpty v-else-if="!groups.length" size="small" description="没有排队或定时的发布" />
    <template v-else>
      <section v-for="group in groups" :key="group.label">
        <h4 class="tp-muted">{{ group.label }}</h4>
        <RouterLink
          v-for="job in group.jobs"
          :key="job.id"
          :to="{ name: 'publish', params: { workspaceId }, query: { view: 'active', job: job.id } }"
          class="row"
        >
          <span class="time">{{ timeLabel(job) }}</span>
          <PlatformBadge size="small" :short="platformById(platforms.data.value, job.platform)?.short ?? '?'" />
          <span class="text">
            <span class="title">{{ job.title || job.work_title || '无标题' }}</span>
            <span class="tp-muted small">{{ job.account_name }}</span>
          </span>
        </RouterLink>
      </section>
    </template>
    <footer>
      <span class="tp-muted small">今天已发布 {{ summary.data.value?.today_succeeded ?? 0 }} 条</span>
      <RouterLink :to="{ name: 'publish-calendar', params: { workspaceId } }" class="link">
        <IconCalendarEvent :size="16" /> 排期日历
      </RouterLink>
    </footer>
  </div>
</template>

<style scoped>
.upcoming {
  display: grid;
  gap: 10px;
}

h4 {
  margin: 0 0 2px;
  font-size: 12px;
  font-weight: 600;
}

.row {
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 6px 4px;
  border-radius: var(--tp-radius);
  color: inherit;
  text-decoration: none;
}

.row:hover {
  background: var(--tp-page);
}

.time {
  flex: none;
  width: 44px;
  font-size: 13px;
  font-weight: 600;
  font-variant-numeric: tabular-nums;
}

.text {
  display: flex;
  flex-direction: column;
  min-width: 0;
}

.title {
  overflow: hidden;
  font-size: 13px;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.small {
  font-size: 12px;
}

footer {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding-top: 8px;
  border-top: 1px solid var(--tp-border);
}

.link {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  color: var(--tp-primary);
  font-size: 13px;
  text-decoration: none;
}
</style>
