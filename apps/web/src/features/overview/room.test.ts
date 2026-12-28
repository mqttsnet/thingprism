import { describe, expect, it } from 'vitest'

import { ACCOUNT_ROW, fit, MORE_LINE, SOURCE_ROW, wished } from './room'

describe('the room for the rows', () => {
  it('shows all of them when they fit, with the air there is', () => {
    expect(fit(8, 336, ACCOUNT_ROW)).toEqual({ rows: 8, height: 42 })
    expect(fit(8, 400, ACCOUNT_ROW)).toEqual({ rows: 8, height: 50 })
    expect(fit(2, 900, ACCOUNT_ROW)).toEqual({ rows: 2, height: 72 })
  })

  it('keeps a line for the rest when they do not', () => {
    // Nine would fit without the line, eight with it.
    expect(fit(12, 380, ACCOUNT_ROW)).toEqual({ rows: 8, height: 44 })
    expect(fit(8, 335, ACCOUNT_ROW).rows).toBe(7)
  })

  it('presses nothing together where there is too little', () => {
    expect(fit(12, 150, ACCOUNT_ROW)).toEqual({ rows: 5, height: 42 })
    expect(fit(3, 0, ACCOUNT_ROW)).toEqual({ rows: 3, height: 42 })
    expect(fit(0, 300, ACCOUNT_ROW).rows).toBe(0)
    // The picture is never lower than this, and both sides fit into it with their last line.
    for (const row of [ACCOUNT_ROW, SOURCE_ROW]) expect(row.fewest * row.least + MORE_LINE).toBeLessThanOrEqual(236)
  })

  it('is glad of as much as the longer side needs', () => {
    expect([wished(8, 2), wished(2, 8), wished(1, 0)]).toEqual([576, 640, 360])
  })
})
