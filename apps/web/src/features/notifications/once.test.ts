import { afterEach, describe, expect, it, vi } from 'vitest'

import { mine } from './once'

describe('the tabs of one browser', () => {
  afterEach(() => {
    localStorage.clear()
    vi.unstubAllGlobals()
  })

  it('show a notification once', async () => {
    expect(await Promise.all([mine('a'), mine('a'), mine('b')])).toEqual([true, false, true])
    expect(await mine('a')).toBe(false)
  })

  it('take turns where the browser has locks', async () => {
    let turn = Promise.resolve<unknown>(undefined)
    const request = vi.fn((_: string, work: () => unknown) => (turn = turn.then(work)))
    vi.stubGlobal('navigator', { locks: { request } })
    expect(await Promise.all([mine('a'), mine('a')])).toEqual([true, false])
    expect(request).toHaveBeenCalledTimes(2)
  })

  it('do not remember for ever, and get over what they cannot read', async () => {
    for (let i = 0; i < 60; i++) await mine(`n${i}`)
    expect(JSON.parse(localStorage.getItem('thingprism.shown')!)).toHaveLength(50)
    localStorage.setItem('thingprism.shown', '{broken')
    expect(await mine('n59')).toBe(true)
  })
})
