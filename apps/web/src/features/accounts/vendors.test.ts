import { describe, expect, it } from 'vitest'

import { toolIcon } from './vendors'

const vendors = new Map([
  ['openai', { icon: 'openai' }],
  ['google', { icon: 'gemini' }],
])

describe('the logo of a tool', () => {
  it('is its own where there is one, else its vendor\'s', () => {
    expect(toolIcon({ icon: 'antigravity', vendor_id: 'google' }, vendors)).toBe('antigravity')
    expect(toolIcon({ icon: 'codex', vendor_id: 'openai' }, vendors)).toBe('openai')
    expect(toolIcon({ icon: 'nobody', vendor_id: 'nobody' }, vendors)).toBeUndefined()
  })
})
