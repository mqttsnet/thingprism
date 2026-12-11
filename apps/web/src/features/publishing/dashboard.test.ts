import { describe, expect, it } from 'vitest'

import type { PublishSummary } from './api'
import { dailyPublished, publishAttention } from './dashboard'
import { dayLabel, timeLabel } from './upcoming'

function summary(awaiting: number, attention: number, ready = 0): PublishSummary {
  return {
    counts: { scheduled: 0, queued: 0, running: 0, awaiting_confirmation: awaiting, succeeded: 0, failed: 0, cancelled: 0 },
    attention,
    ready,
    today_succeeded: 0,
    next_scheduled_at: null,
  }
}

describe('publishing on the 工作台', () => {
  it('splits what needs a person into unconfirmed posts and recent failures', () => {
    expect(publishAttention(summary(2, 5), 'w1').map((i) => [i.label, i.tone])).toEqual([
      ['2 条发布结果待确认', 'warning'],
      ['3 条发布失败', 'error'],
    ])
    expect(publishAttention(summary(0, 1), 'w1').map((i) => i.label)).toEqual(['1 条发布失败'])
    expect(publishAttention(summary(0, 0), 'w1')).toEqual([])
  })

  it('lists semi-automatic posts waiting to be published apart from unconfirmed ones', () => {
    expect(publishAttention(summary(3, 4, 2), 'w1').map((i) => [i.label, i.action])).toEqual([
      ['2 条已填好，等你发布', '去发布'],
      ['1 条发布结果待确认', '去确认'],
      ['1 条发布失败', '去处理'],
    ])
  })

  it('adds the platforms together for each of the last days, with the days without posts as 0', () => {
    const today = new Date(2026, 11, 9, 15)
    const daily = [
      { day: '2026-12-09', platform: 'douyin', published: 2 },
      { day: '2026-12-09', platform: 'xiaohongshu', published: 1 },
      { day: '2026-12-07', platform: 'kuaishou', published: 4 },
      { day: '2026-11-30', platform: 'kuaishou', published: 9 },
    ]
    expect(dailyPublished(daily, 4, today)).toEqual([0, 4, 0, 3])
  })

  it('labels the next posts by day and time', () => {
    const now = new Date(2026, 11, 9, 15)
    const at = (d: number, h: number, m = 0) => ({ status: 'scheduled' as const, scheduled_at: new Date(2026, 11, d, h, m).toISOString() })
    expect(dayLabel(at(9, 18), now)).toBe('今天')
    expect(dayLabel(at(10, 9), now)).toBe('明天')
    expect(dayLabel(at(11, 9), now)).toBe('12月11日 周五')
    expect(dayLabel({ status: 'queued', scheduled_at: null }, now)).toBe('现在')
    expect(timeLabel(at(10, 9, 5))).toBe('09:05')
    expect(timeLabel({ status: 'running', scheduled_at: null })).toBe('发布中')
    expect(timeLabel({ status: 'queued', scheduled_at: null })).toBe('排队')
  })
})
