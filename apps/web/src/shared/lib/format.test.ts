import { describe, expect, it } from 'vitest'

import { formatTokens } from './format'

describe('formatTokens', () => {
  it('keeps small counts and shortens large ones', () => {
    expect(formatTokens(812)).toBe('812')
    expect(formatTokens(1000)).toBe('1k')
    expect(formatTokens(6140)).toBe('6.1k')
    expect(formatTokens(18_400)).toBe('18.4k')
    expect(formatTokens(250_000)).toBe('250k')
    expect(formatTokens(1_230_000)).toBe('1.2M')
  })
})
