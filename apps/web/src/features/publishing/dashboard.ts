import { IconSend } from '@tabler/icons-vue'

import type { AttentionItem, AttentionSource, DashboardPanel, DashboardStat } from '@/app/dashboard'
import { fetchInsights, periodDays, type DayCount } from '@/features/insights/api'

import { fetchSummary, type PublishSummary } from './api'
import UpcomingPublishes from './components/UpcomingPublishes.vue'

/**
 * Lines of 需要处理: semi-automatic posts filled in and waiting to be published, posts whose
 * outcome a person has to check, and recent failures.
 */
export function publishAttention(summary: PublishSummary, workspaceId: string): AttentionItem[] {
  const to = { name: 'publish', params: { workspaceId } }
  const awaiting = summary.counts.awaiting_confirmation
  const ready = Math.min(summary.ready ?? 0, awaiting)
  const unconfirmed = awaiting - ready
  const failed = Math.max(0, summary.attention - awaiting)
  const lines: AttentionItem[] = []
  if (ready)
    lines.push({
      id: 'publish-ready',
      label: `${ready} 条已填好，等你发布`,
      hint: '半自动发布：打开填好的页面核对，自己点发布',
      count: ready,
      tone: 'info',
      action: '去发布',
      to,
    })
  if (unconfirmed)
    lines.push({
      id: 'publish-unconfirmed',
      label: `${unconfirmed} 条发布结果待确认`,
      hint: '平台没有给回执，去平台上看一眼再记录结果',
      count: unconfirmed,
      tone: 'warning',
      action: '去确认',
      to,
    })
  if (failed)
    lines.push({
      id: 'publish-failed',
      label: `${failed} 条发布失败`,
      hint: '近 7 天，看原因后重试或改期',
      count: failed,
      tone: 'error',
      action: '去处理',
      to,
    })
  return lines
}

/** Posts that went out on each of the last `days` days, oldest first, every platform together. */
export function dailyPublished(daily: DayCount[], days: number, today: Date = new Date()): number[] {
  const perDay = new Map<string, number>()
  for (const d of daily) perDay.set(d.day, (perDay.get(d.day) ?? 0) + d.published)
  return periodDays(days, today).map((day) => perDay.get(day) ?? 0)
}

export const attention: AttentionSource[] = [
  { id: 'publishing', order: 10, fetch: async (workspaceId) => publishAttention(await fetchSummary(workspaceId), workspaceId) },
]

export const stats: DashboardStat[] = [
  {
    id: 'published-week',
    label: '近 7 天发布',
    icon: IconSend,
    tone: 'success',
    order: 30,
    async fetch(workspaceId) {
      const insights = await fetchInsights(workspaceId, { days: 7, platform: null, accountId: null })
      const trend = dailyPublished(insights.daily, 7)
      return { value: trend.reduce((a, b) => a + b, 0), hint: `今天 ${trend.at(-1) ?? 0} 条`, trend }
    },
    to: (workspaceId) => ({ name: 'insights', params: { workspaceId } }),
  },
]

export const panels: DashboardPanel[] = [{ id: 'publish-upcoming', title: '接下来的发布', order: 5, component: UpcomingPublishes }]
