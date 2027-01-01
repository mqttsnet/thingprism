import { describe, expect, it } from 'vitest'

import { isUpdating, stepFor } from './toolUpdate'

const stuck = { fix: 'tool_update', provider: 'a', state_reason: { code: 'tool_needs_newer', text: '', params: { here: '1.19.6' } } } as never
const computer = (version: string, state?: string, provider = 'a') =>
  ({ tools: [{ provider, mode: 'cli', version }], packages: state ? [{ provider, state }] : [] }) as never

describe('a window whose tool is too old', () => {
  it('offers the update, and the start once it is there', () => {
    expect(stepFor(stuck, computer('1.19.6'))).toBe('tool_update')
    expect(stepFor(stuck, computer('2.7.0'))).toBe('retry')
    expect(stepFor(stuck, computer('2.7.0', undefined, 'b'))).toBe('tool_update')
    expect(stepFor(stuck, undefined)).toBe('tool_update')
  })

  it('leaves the other steps as they are', () => {
    expect(stepFor({ fix: 'proxy', provider: 'a', state_reason: null } as never, computer('2.7.0'))).toBe('proxy')
    expect(stepFor({ fix: null, provider: 'a', state_reason: null } as never, undefined)).toBe('retry')
  })

  it('knows that it is going on', () => {
    expect(isUpdating(stuck, computer('1.19.6', 'running'))).toBe(true)
    expect(isUpdating(stuck, computer('1.19.6', 'failed'))).toBe(false)
    expect(isUpdating(stuck, computer('1.19.6', 'running', 'b'))).toBe(false)
  })
})
