import { describe, expect, it } from 'vitest'

import type { Device } from './api'
import { deviceIcon, routeText } from './routesText'

describe('how a computer is reached', () => {
  const routes = [
    { kind: 'lan', latency_ms: null, reason: null },
    { kind: 'tailscale', latency_ms: 28, reason: null },
  ] as Device['routes']

  it('is said with the time it takes, when that is known', () => {
    expect(routeText({ route: 'tailscale', routes })).toBe('Tailscale · 28 ms')
    expect(routeText({ route: 'lan', routes })).toBe('同一网络')
    expect(routeText({ route: null, routes })).toBe('')
  })

  it('has an icon for what kind of computer it is', () => {
    expect(deviceIcon({ is_this: true, os: 'Ubuntu 24.04' })).toBe('laptop')
    expect(deviceIcon({ is_this: false, os: 'Ubuntu 24.04' })).toBe('server')
    expect(deviceIcon({ is_this: false, os: 'Windows 11' })).toBe('pc')
  })
})
