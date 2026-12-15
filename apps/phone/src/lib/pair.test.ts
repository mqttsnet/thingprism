import { afterEach, describe, expect, it, vi } from 'vitest'

import { pairingCode } from './pair'

describe('pairing page', () => {
  afterEach(() => vi.unstubAllGlobals())

  it('reads the code from the link', () => {
    expect(pairingCode({ code: 'abc' })).toBe('abc')
    expect(pairingCode({ code: '  abc  ' })).toBe('abc')
    expect(pairingCode({ code: '' })).toBeNull()
    expect(pairingCode({})).toBeNull()
    expect(pairingCode({ code: ['a', 'b'] })).toBeNull()
  })

  it('exchanges the code at /api/auth/pair and reports a refused one', async () => {
    const calls: { url: string; body: unknown }[] = []
    // The client sends same-origin paths; outside a page they need an origin.
    const Native = Request
    vi.stubGlobal(
      'Request',
      class extends Native {
        constructor(input: RequestInfo | URL, init?: RequestInit) {
          super(typeof input === 'string' && input.startsWith('/') ? `http://phone.test${input}` : input, init)
        }
      },
    )
    vi.stubGlobal(
      'fetch',
      vi.fn(async (request: Request) => {
        calls.push({ url: request.url, body: await request.clone().json() })
        if (calls.length === 1) return Response.json({ id: 'u1', email: 'a', display_name: 'A', platform_role: 'user' })
        return Response.json(
          { error: { code: 'pairing_code_invalid', message: '配对码无效或已过期', details: null } },
          { status: 401 },
        )
      }),
    )
    vi.resetModules()
    const { pair } = await import('./pair')
    await pair('good-code')
    expect(calls[0]).toEqual({ url: expect.stringMatching(/\/api\/auth\/pair$/), body: { code: 'good-code' } })
    await expect(pair('used-code')).rejects.toMatchObject({ status: 401, code: 'pairing_code_invalid' })
  })
})
