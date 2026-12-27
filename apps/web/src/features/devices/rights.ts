import type { Schemas } from '@/shared/api/client'

import type { Device, DeviceAllow } from './api'

type Told = Schemas['DeviceOut']

/**
 * Whose computer it is, which is more than being allowed to use it (`mine` in the server's answer). The
 * one the server runs on belongs to whoever runs the server: in the desktop app that is its user.
 */
export function belongsTo(device: Pick<Told, 'owner_id' | 'kind'>, who: { id: string; platform_role: string } | null): boolean {
  if (!who) return false
  return device.owner_id ? device.owner_id === who.id : device.kind === 'embedded' && who.platform_role === 'superadmin'
}

/** Everything on one's own; on somebody else's what they allow, and only once it is open to the team. */
export function may(device: Pick<Device, 'own' | 'mine' | 'allow'>, right: keyof DeviceAllow): boolean {
  return device.own || (device.mine && device.allow[right])
}

/** Computers of one's own where official tools can be. A server in its container is none. */
export function ownComputers(devices: readonly Device[]): Device[] {
  return devices.filter((d) => d.own && !d.container)
}

/** Computers that are on and may be used for something: this one first, then one's own. */
export function readyDevices(devices: readonly Device[], right: keyof DeviceAllow): Device[] {
  return devices.filter((d) => d.online && !d.container && !d.problem && may(d, right)).sort((a, b) => Number(b.is_this) - Number(a.is_this) || Number(b.own) - Number(a.own))
}
