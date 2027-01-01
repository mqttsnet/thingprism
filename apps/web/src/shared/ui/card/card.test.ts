import { mount } from '@vue/test-utils'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { h } from 'vue'

import { BRAND_ICONS } from '../../icons/sprite'
import { tintOf } from '../../icons/tints'
import { TINTS } from '@/assets/icons/tints'
import { contrast, themeSwatches } from '@/app/theme'

import CardGrid from './CardGrid.vue'
import EntityCard from './EntityCard.vue'
import { levelOf } from './levels'
import { facts, meters, type CardModel } from './types'

const model = (more: Partial<CardModel> = {}): CardModel => ({ id: 'a', icon: 'key', title: '公司', ...more })
const card = (more: Partial<CardModel> = {}, props: Record<string, unknown> = {}) => mount(EntityCard, { props: { model: model(more), ...props } })
const meter = (value: number | null, more = {}) => meters({ key: 'week', label: '本周', value, ...more })

describe('a card', () => {
  it('says who it is, and leaves out what it does not have', () => {
    const page = card({ sub: 'mei@example.com', badges: [{ text: 'Plus', kind: 'plan' }] })
    expect(page.text()).toBe('公司Plusmei@example.com')
    expect(page.find('.tp-card-foot').exists()).toBe(false)
    expect(page.find('.tp-card-ring').exists()).toBe(false)
  })

  it('warns of little and of nothing in the same colours on every page', () => {
    expect([null, 100, 20, 19, 1, 0].map((left) => levelOf(left))).toEqual(['fine', 'fine', 'fine', 'low', 'low', 'out'])
    expect(levelOf(55, 60), 'where a page has another limit').toBe('low')
    expect(card({ ring: { left: 14, label: '还剩 14%' } }).get('.tp-card-mark').classes()).toContain('low')
    expect(card({ blocks: [meter(0)] }).get('.tp-card-meters > div').classes()).toContain('out')
  })

  it('says in words what its ring is', () => {
    const mark = card({ ring: { left: 63, label: '最紧的一项还剩 63%' } }).get('.tp-card-mark')
    expect(mark.attributes('title')).toBe('最紧的一项还剩 63%')
    expect(mark.text(), 'for who cannot see it').toBe('最紧的一项还剩 63%')
  })

  it('tells what several have together, and not only how full each is', () => {
    const items = [{ key: 'a', label: '工作 63%', size: 63, color: '#123456' }, { key: 'b', label: '备用 0%', size: 0, color: '#654321' }]
    const shares = card({ blocks: [{ type: 'shares', items, label: '「写代码」的剩余', total: { label: '合计剩余', left: 18 } }] }).get('.tp-card-shares')
    expect(shares.text()).toBe('合计剩余18%')
    expect(shares.classes()).toContain('low')
    expect(shares.findAll('.parts > span')).toHaveLength(2)
  })

  it('draws a limit as a meter with its value, and an unknown one as not known', () => {
    const known = card({ blocks: [meter(53, { pace: 58 })] }).get('.tp-card-bar')
    expect(known.attributes()).toMatchObject({ role: 'meter', 'aria-valuenow': '53', 'aria-label': '公司 · 本周' })
    expect(known.get('i').attributes('style')).toContain('53%')
    expect(known.get('u').attributes('style')).toContain('58%')
    const unknown = card({ blocks: [meter(null)] })
    expect(unknown.get('.tp-card-bar').attributes('role')).toBe('img')
    expect(unknown.find('.tp-card-bar i').exists(), 'neither empty nor full').toBe(false)
  })

  it('leads somewhere from everywhere but its buttons', async () => {
    const pressed = vi.fn()
    const page = card({ actions: [{ icon: 'refresh', label: '刷新', press: pressed }, { icon: 'run', label: '工作', kind: 'main', press: pressed }], toggle: { on: true, label: '启用', change: pressed } }, { opens: true })
    await page.get('.tp-card-open').trigger('click')
    await page.trigger('click')
    expect(page.emitted('open')).toHaveLength(2)
    for (const button of page.findAll('.tp-card-actions button')) await button.trigger('click')
    await page.get('[role=switch]').trigger('click')
    expect(pressed).toHaveBeenCalledTimes(3)
    expect(pressed).toHaveBeenLastCalledWith(false)
    expect(page.emitted('open')).toHaveLength(2)
    expect(page.get('.tp-card-actions button').attributes('aria-label'), 'says whose button it is').toContain('公司')
  })

  it('takes the facts there are', () => {
    expect(facts(false, null, undefined)).toBeNull()
    const page = card({ blocks: [facts(false, { icon: 'window', text: '2 个窗口' }, { flag: 'JP', text: '东京 1', more: '86 ms', warn: true })] })
    expect(page.findAll('.tp-card-facts > span').map((f) => f.text())).toEqual(['2 个窗口', '东京 186 ms'])
    expect(page.find('.tp-card-facts .warn').exists()).toBe(true)
  })

  it('shows failed checks as failed', () => {
    const page = card({ blocks: [{ type: 'figure', label: '延迟', value: '86', unit: 'ms', trend: [86, 0, 400], trendKind: 'checks' }] })
    expect(page.findAll('.tp-card-trend i').map((bar) => bar.classes().join())).toEqual(['', 'failed', 'slow'])
    expect(page.get('.tp-card-trend').attributes('aria-label')).toContain('3')
  })

  describe('with a time', () => {
    beforeEach(() => vi.useFakeTimers({ now: new Date('2027-01-02T10:00:00Z') }))
    afterEach(() => void vi.useRealTimers())

    it('counts down by the second in the last hour', async () => {
      const page = card({ blocks: [meter(14, { until: '2027-01-02T10:47:18Z' })] })
      expect(page.get('.tp-card-note').text()).toBe('47 分 18 秒后恢复')
      await vi.advanceTimersByTimeAsync(3000)
      expect(page.get('.tp-card-note').text()).toBe('47 分 15 秒后恢复')
      expect(card({ blocks: [meter(14, { until: '2027-01-05T15:30:00Z' })] }).get('.tp-card-note').text()).toBe('3 天 5 小时后恢复')
      expect(card({ blocks: [meter(0, { until: '2027-01-02T09:00:00Z' })] }).get('.tp-card-note').text()).toBe('马上恢复')
    })
  })
})

describe('many cards', () => {
  const items = [{ id: 'a', own: '一' }, { id: 'b', own: '二' }]
  const grid = (props: Record<string, unknown> = {}, slots = {}) =>
    mount(CardGrid, { props: { items, card: (item: (typeof items)[number]) => model({ id: item.id, title: item.own, blocks: [{ type: 'slot', name: 'mine' }] }), ...props } as never, slots })

  it('give each page a place for what only it has', () => {
    const page = grid({}, { 'block-mine': ({ item }: { item: { own: string } }) => h('em', `自己的 ${item.own}`), actions: () => h('button', '做') })
    expect(page.findAll('em').map((e) => e.text())).toEqual(['自己的 一', '自己的 二'])
    expect(page.findAll('.tp-card-foot button')).toHaveLength(2)
  })

  it('can be selected only where the page wants that', async () => {
    expect(grid().find('input').exists()).toBe(false)
    const page = grid({ selected: new Set(['a']), selectLabel: (item: { own: string }) => `选择 ${item.own}` })
    await page.findAll('input')[1]!.trigger('change')
    expect(page.emitted('update:selected')![0]).toEqual([new Set(['a', 'b'])])
    expect(page.findAll('input')[1]!.attributes('aria-label')).toBe('选择 二')
  })
})

describe('the colour of a logo', () => {
  it('is there for every logo, and for no other', () => {
    expect(Object.keys(TINTS).sort()).toEqual([...BRAND_ICONS].sort())
  })

  it('can be seen in both themes', () => {
    for (const icon of [...BRAND_ICONS, 'somebody-new']) {
      const tint = tintOf(icon)
      for (const theme of ['light', 'dark'] as const) expect(contrast(tint[theme], themeSwatches(theme).surface), `${icon} ${theme}`).toBeGreaterThanOrEqual(3)
    }
  })
})
