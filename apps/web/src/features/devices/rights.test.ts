import { describe, expect, it } from 'vitest'

import type { Device } from './api'
import { belongsTo, may, ownComputers, readyDevices } from './rights'

const none = { view: false, run: false, manage: false }
const device = (id: string, fields: Partial<Device>): Device => ({ id, online: true, is_this: false, own: true, mine: true, allow: none, ...fields }) as Device

describe('whose computer it is', () => {
  const ben = { id: 'ben', platform_role: 'user' }
  const root = { id: 'root', platform_role: 'superadmin' }

  it('is its owner, and for the server’s own whoever runs the server', () => {
    expect([belongsTo({ owner_id: 'ben', kind: 'runner' }, ben), belongsTo({ owner_id: 'ben', kind: 'runner' }, root)]).toEqual([true, false])
    expect([belongsTo({ owner_id: null, kind: 'embedded' }, root), belongsTo({ owner_id: null, kind: 'embedded' }, ben)]).toEqual([true, false])
    expect(belongsTo({ owner_id: 'ben', kind: 'runner' }, null)).toBe(false)
  })
})

describe('rights on a computer', () => {
  it('are everything on an own one', () => {
    expect(may(device('a', {}), 'manage')).toBe(true)
  })

  it("are what the owner allows on somebody else's, when it is open to the team", () => {
    const shared = { own: false, allow: { ...none, view: true, run: true } }
    expect([may(device('a', shared), 'run'), may(device('a', shared), 'manage')]).toEqual([true, false])
    expect(may(device('a', { ...shared, mine: false }), 'run')).toBe(false)
  })

  it('count only while it is on; this computer comes first', () => {
    const list = [device('far', {}), device('off', { online: false }), device('here', { is_this: true }), device('server', { container: true })]
    expect(readyDevices(list, 'run').map((d) => d.id)).toEqual(['here', 'far'])
    expect(ownComputers([...list, device('theirs', { own: false })]).map((d) => d.id)).toEqual(['far', 'off', 'here'])
  })
})
