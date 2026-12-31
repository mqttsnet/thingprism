import { afterEach, describe, expect, it } from 'vitest'

import { setupToken, takeSetupToken } from './setupToken'

afterEach(() => window.history.replaceState(null, '', '/'))

describe('the setup token in the address', () => {
  it('is read once and leaves the address at once', () => {
    window.history.replaceState(null, '', '/setup#setup_token=synthetic-token')
    const before = window.history.length
    takeSetupToken()
    expect(setupToken()).toBe('synthetic-token')
    expect(window.location.href).not.toContain('token')
    expect(window.location.pathname).toBe('/setup')
    expect(window.history.length).toBe(before)
  })

  it('leaves another part of an address alone', () => {
    window.history.replaceState(null, '', '/w/1/settings/security#devices')
    takeSetupToken()
    expect(window.location.hash).toBe('#devices')
  })
})
