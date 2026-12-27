import { t } from '@/shared/i18n/text'

import type { Device, RouteKind } from './api'

/** The ways to another computer, best first. */
export const ROUTE_ICONS: Record<RouteKind, string> = { self: 'laptop', lan: 'wifi', tailscale: 'tailscale', server: 'cloud' }
export const REMOTE_ROUTES = ['lan', 'tailscale', 'server'] as const

/** 「Tailscale · 28 ms」 */
export function routeText(device: Pick<Device, 'route' | 'routes'>): string {
  if (!device.route) return ''
  const latency = device.routes.find((r) => r.kind === device.route)?.latency_ms
  return [t(`devices.route.${device.route}`), latency == null ? '' : t('time.milliseconds', { value: latency })].filter(Boolean).join(' · ')
}

export function deviceIcon({ is_this, container }: Pick<Device, 'is_this' | 'container'>): string {
  if (container) return 'server'
  return is_this ? 'laptop' : 'pc'
}
