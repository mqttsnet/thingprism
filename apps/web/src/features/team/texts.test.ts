import { describe, expect, it } from 'vitest'

import '@/app/i18n'

import { shareKey, tokensFrom, workedText } from './texts'

describe('time worked', () => {
  it('tells what nobody knows from nothing', () => {
    expect(workedText(null)).toBe('不清楚')
    expect(workedText(0)).toBe('—')
    expect(workedText(20)).toBe('不到 1 分钟')
    expect(workedText(42 * 60)).toBe('42 分钟')
    expect(workedText(3600 * 2)).toBe('2 小时')
    expect(workedText(3600 + 1200)).toBe('1 小时 20 分')
  })
})

describe('a limit as it is typed', () => {
  it('counts in millions unless it says otherwise', () => {
    expect(tokensFrom('40')).toBe(40_000_000)
    expect(tokensFrom(' 1.5 M ')).toBe(1_500_000)
    expect(tokensFrom('500k')).toBe(500_000)
    for (const odd of ['', 'much', '-3', '0']) expect(tokensFrom(odd)).toBeNull()
  })
})

describe('what is shared', () => {
  it('has a key of its own, also without a target', () => {
    expect(shareKey({ kind: 'toolkit', target_id: null })).toBe('toolkit/')
    expect(shareKey({ kind: 'pool', target_id: 'p' })).toBe('pool/p')
  })
})
