import type { Device, DeviceAllow } from './api'

/**
 * What somebody may do on a computer: everything on their own unless it was paired with less, and
 * what its owner allows on somebody else's.
 */
export function may(device: Pick<Device, 'mine' | 'allow' | 'granted'>, right: keyof DeviceAllow): boolean {
  if (!device.mine) return device.allow[right]
  return device.granted ? device.granted[right] : true
}

/** Computers of one's own where official tools can be. A server in its container is none. */
export function ownComputers(devices: readonly Device[]): Device[] {
  return devices.filter((d) => d.mine && !d.container)
}

/** Computers that are on and may be used for something, this one first. */
export function readyDevices(devices: readonly Device[], right: keyof DeviceAllow): Device[] {
  return devices.filter((d) => d.online && !d.container && !d.problem && may(d, right)).sort((a, b) => Number(b.is_this) - Number(a.is_this))
}
