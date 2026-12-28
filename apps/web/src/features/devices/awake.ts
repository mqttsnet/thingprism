import type { Device } from './api'

/** Whether the owner can be offered to keep this computer awake. In a container there is no computer to keep awake. */
export const canStayAwake = (device: Device) => device.own && !device.container

/**
 * Which text (devices.awake.*) says what the computer does about it now. Without news from it, or while
 * nothing works, that is what the setting means.
 */
export function awakeText(device: Pick<Device, 'keep_awake' | 'awake' | 'online'>): 'hint' | 'holding' | 'battery' | 'unavailable' {
  if (!device.keep_awake || !device.online) return 'hint'
  return device.awake === 'holding' || device.awake === 'battery' || device.awake === 'unavailable' ? device.awake : 'hint'
}
