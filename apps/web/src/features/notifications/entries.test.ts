import { describe, expect, it } from 'vitest'

import type { Category } from './api'
import { byDay, type Entry } from './entries'

const NOW = new Date(2027, 0, 1, 14, 0)
const entry = (key: string, kind: Category, hoursAgo: number): Entry => ({
  key,
  kind,
  face: { title: key },
  at: new Date(NOW.getTime() - hoursAgo * 3_600_000).toISOString(),
  actions: [],
})
const keys = (stacks: { entries: Entry[] }[]) => stacks.map((stack) => stack.entries.map((one) => one.key))

describe('what has happened', () => {
  const news = [entry('d', 'finished', 15), entry('a', 'finished', 1), entry('b', 'finished', 2), entry('c', 'quota_back', 3), entry('e', 'finished', 4)]

  it('stands by day, newest first, and what follows one another on a stack', () => {
    const { today, earlier } = byDay(news, NOW)
    expect(keys(today)).toEqual([['a', 'b'], ['c'], ['e']])
    expect(keys(earlier)).toEqual([['d']])
  })

  it('keeps a stack the same one while cards come and go, so that an open one stays open', () => {
    const named = (list: Entry[]) => Object.fromEntries(byDay(list, NOW).today.map((stack) => [stack.key, stack.entries.length]))
    expect(named(news)).toEqual({ 'finished-2': 2, 'quota_back-1': 1, 'finished-1': 1 })
    expect(named([entry('new', 'finished', 0), ...news]), 'one more on top').toEqual({ 'finished-2': 3, 'quota_back-1': 1, 'finished-1': 1 })
    expect(named(news.filter((one) => one.key !== 'a')), 'the top one gone').toEqual({ 'finished-2': 1, 'quota_back-1': 1, 'finished-1': 1 })
  })
})
