import { describe, expect, it } from 'vitest'

import type { Device } from './api'
import { awakeText, canStayAwake } from './awake'

const device = (more: Partial<Device>) => ({ own: true, container: false, online: true, keep_awake: true, awake: 'idle', ...more }) as Device

describe('staying awake', () => {
  it('is offered for a computer of one’s own, not for a container', () => {
    expect(canStayAwake(device({}))).toBe(true)
    expect(canStayAwake(device({ own: false }))).toBe(false)
    expect(canStayAwake(device({ container: true }))).toBe(false)
  })

  it('says what the computer does now', () => {
    expect(awakeText(device({ awake: 'holding' }))).toBe('holding')
    expect(awakeText(device({ awake: 'battery' }))).toBe('battery')
    expect(awakeText(device({ awake: 'unavailable' }))).toBe('unavailable')
  })

  it('says what the setting means while there is nothing to tell', () => {
    expect(awakeText(device({ awake: 'idle' }))).toBe('hint')
    expect(awakeText(device({ awake: null }))).toBe('hint')
    // The last thing a computer said before it was turned off, or before the setting was, is no news.
    expect(awakeText(device({ awake: 'holding', keep_awake: false }))).toBe('hint')
    expect(awakeText(device({ awake: 'holding', online: false }))).toBe('hint')
  })
})
