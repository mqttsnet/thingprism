import type { Job } from './api'

const weekday = new Intl.DateTimeFormat('zh-CN', { weekday: 'short' })

function startOfDay(date: Date): number {
  return new Date(date.getFullYear(), date.getMonth(), date.getDate()).getTime()
}

/** The day a queued post goes out: 现在 for the queue, 今天, 明天, otherwise 「12月11日 周五」. */
export function dayLabel(job: Pick<Job, 'status' | 'scheduled_at'>, now: Date = new Date()): string {
  if (job.status !== 'scheduled' || !job.scheduled_at) return '现在'
  const at = new Date(job.scheduled_at)
  const days = Math.round((startOfDay(at) - startOfDay(now)) / 86_400_000)
  if (days <= 0) return '今天'
  if (days === 1) return '明天'
  return `${at.getMonth() + 1}月${at.getDate()}日 ${weekday.format(at)}`
}

/** 「09:30」 for a scheduled post, otherwise what is happening now. */
export function timeLabel(job: Pick<Job, 'status' | 'scheduled_at'>): string {
  if (job.status === 'running') return '发布中'
  if (job.status !== 'scheduled' || !job.scheduled_at) return '排队'
  const at = new Date(job.scheduled_at)
  return `${String(at.getHours()).padStart(2, '0')}:${String(at.getMinutes()).padStart(2, '0')}`
}
