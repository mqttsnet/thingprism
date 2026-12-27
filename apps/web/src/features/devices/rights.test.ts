import { describe, expect, it } from 'vitest'

import type { Device } from './api'
import { may, readyDevices } from './rights'

const all = { view: true, run: true, manage: true }
const none = { view: false, run: false, manage: false }
const device = (id: string, fields: Partial<Device>): Device =>
  ({ id, online: true, is_this: false, mine: true, allow: none, granted: null, ...fields }) as Device

describe('rights on a computer', () => {
  it('are everything on an own one, unless it was paired with less', () => {
    expect(may(device('a', {}), 'manage')).toBe(true)
    expect(may(device('a', { granted: { ...none, view: true } }), 'manage')).toBe(false)
  })

  it("are what the owner allows on somebody else's", () => {
    expect(may(device('a', { mine: false, granted: all }), 'run')).toBe(false)
    expect(may(device('a', { mine: false, allow: { ...none, run: true } }), 'run')).toBe(true)
  })

  it('count only while it is on; this computer comes first', () => {
    const list = [device('far', {}), device('off', { online: false }), device('here', { is_this: true })]
    expect(readyDevices(list, 'run').map((d) => d.id)).toEqual(['here', 'far'])
  })
})
