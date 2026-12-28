import { describe, expect, it } from 'vitest'

import { nextColor } from './colors'

const accounts = (...colors: string[]) => colors.map((color) => ({ color }))

describe('the colour of a new account', () => {
  it('is the first one nobody has', () => {
    expect(nextColor([])).toBe('1')
    expect(nextColor(accounts('1', '2', '4'))).toBe('3')
  })

  it('is the least used one when all are taken', () => {
    expect(nextColor(accounts('1', '2', '3', '4', '5', '6', '7', '8', '1', '2'))).toBe('3')
  })

  it('does not count colours people chose themselves', () => {
    expect(nextColor(accounts('h40', 'h40', '1'))).toBe('2')
  })
})
