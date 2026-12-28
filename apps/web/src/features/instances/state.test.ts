import { describe, expect, it } from 'vitest'

import { isWorthShowing } from './state'

describe('windows with a colleague’s own account', () => {
  it('stand in the list while they take up the computer', () => {
    expect(isWorthShowing({ theirs: true, state: 'running' })).toBe(true)
    expect(isWorthShowing({ theirs: true, state: 'stopped' })).toBe(false)
    expect(isWorthShowing({ theirs: false, state: 'stopped' })).toBe(true)
  })
})
