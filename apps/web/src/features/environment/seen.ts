import { t } from '@/shared/i18n/text'
import { languageText, zoneText } from '@/shared/lib/region'

import type { Environment } from './api'

/** One line of 「网站看到的」. */
export interface SeenLine {
  key: string
  name: string
  value: string
  /** `true`: seen by a check and as set. `false`: a check saw something else. `null`: not looked at. */
  good: boolean | null
}

type Shown = Pick<Environment, 'used_timezone' | 'used_locale' | 'geolocation' | 'webrtc_proxy_only' | 'applies' | 'check'>

/**
 * What a website sees of an account. Before a check that is what is set, and it is not called good.
 * Where the way a page opens cannot do something, the line says so instead of promising it.
 */
export function seenLines(environment: Shown, exitIp: string | null | undefined, proxied: boolean, now: Date): SeenLine[] {
  const { check, applies } = environment
  const seen = check?.seen ?? null
  const differs = (...items: string[]) => items.some((item) => (check?.differs as string[] | undefined)?.includes(item))
  const verdict = (known: unknown, ...items: string[]) => (seen && known != null ? !differs(...items) : null)
  const computer = t('environment.asComputer')

  const zone = seen?.timezone ?? (applies.timezone ? environment.used_timezone : null)
  const language = seen?.locale ?? (applies.locale ? environment.used_locale : null)
  // Only a check knows whether something leaks; before it this says what is set.
  const kept = seen?.webrtc ?? environment.webrtc_proxy_only
  const webrtc = !proxied ? 'webrtcOpen' : !kept ? 'webrtcLeak' : seen?.webrtc == null ? 'webrtcSet' : 'webrtcSafe'
  /** A page may be asked for in one language and write its dates in another; then the line names both. */
  const dates = differs('dates') && seen?.dates ? t('environment.datesIn', { language: languageText(seen.dates) }) : ''
  const system = [seen?.system, seen?.browser].filter(Boolean).join(' · ')
  const graphics = [seen?.webgl_renderer && shortRenderer(seen.webgl_renderer), seen?.webgl_hash].filter(Boolean).join(' · ')
  /** After a check, a line it could not read says so and is not left out. */
  const unknown = seen ? t('common.unknown') : ''
  const line = (key: string, value: string, good: boolean | null): SeenLine => ({ key, name: t(`environment.seen.${key}`), value, good })

  return [
    line('exit', seen?.exit_ip ?? exitIp ?? t(proxied ? 'common.unknown' : 'environment.computerAddress'), verdict(seen?.exit_ip, 'exit_ip')),
    line('timezone', zone ? zoneText(zone, now) : computer, verdict(seen?.timezone, 'timezone')),
    line('locale', [language ? languageText(language) : computer, dates].filter(Boolean).join(' · '), verdict(seen?.locale, 'locale', 'dates')),
    line('webrtc', (proxied && seen?.webrtc == null && unknown) || t(`environment.${webrtc}`), proxied ? verdict(seen?.webrtc, 'webrtc') : null),
    line('geolocation', t(`environment.geo.${environment.geolocation}`), null),
    line('storage', t('environment.storage'), null),
    ...(system ? [line('system', system, null)] : []),
    ...(graphics || unknown ? [line('webgl', graphics || unknown, null)] : []),
    ...(seen ? [line('canvas', seen.canvas_hash ?? unknown, null)] : []),
  ]
}

/** `ANGLE (Apple, ANGLE Metal Renderer: Apple M6, Unspecified Version)` is an Apple M6. */
export function shortRenderer(renderer: string): string {
  const inside = /^ANGLE \((.*)\)$/.exec(renderer)?.[1]
  if (!inside) return renderer
  const parts = inside.split(', ')
  const named = (parts[1] ?? inside).replace(/^ANGLE [\w ]*Renderer: /, '').replace(/ Direct3D\d+.*$/, '')
  return named.trim() || renderer
}
