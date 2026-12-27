import type { Device } from './api'

/** A server in its container, the computer the app runs on, or another one. */
export function deviceIcon({ is_this, container }: Pick<Device, 'is_this' | 'container'>): string {
  if (container) return 'server'
  return is_this ? 'laptop' : 'pc'
}
