import { hasText, t } from '@/shared/i18n/text'
import { formatTokens } from '@/shared/lib/format'

import type { PermissionItem, ShareRef, SharedThing } from './api'

/** What a permission allows. The server's own words, for one this page does not know yet. */
export const permissionText = ({ key, label }: Pick<PermissionItem, 'key' | 'label'>) => (hasText(`team.permission.${key}`) ? t(`team.permission.${key}`) : label)

/** Tokens a month: a number, or no limit. */
export const limitText = (tokens: number | null) => (tokens === null ? t('team.limit.none') : formatTokens(tokens))

/** How long the AI worked. `null` is not nothing: nobody could tell. */
export function workedText(seconds: number | null): string {
  if (seconds === null) return t('team.usage.unknownTime')
  if (seconds < 60) return seconds > 0 ? t('team.usage.underMinute') : '—'
  const minutes = Math.round(seconds / 60)
  if (minutes < 60) return t('time.minutes', { count: minutes })
  const hours = Math.floor(minutes / 60)
  return minutes % 60 ? t('time.hoursMinutes', { hours, minutes: minutes % 60 }) : t('time.hours', { count: hours })
}

export const shareKey = ({ kind, target_id: target }: ShareRef) => `${kind}/${target ?? ''}`

/** The team's skills are one thing without a name of their own. */
export const shareName = (thing: { kind: ShareRef['kind']; name: string }) => (thing.kind === 'toolkit' ? t('team.share.toolkit') : thing.name)

const ICONS: Record<ShareRef['kind'], string> = { pool: 'pool', seat: 'users', proxy: 'globe', toolkit: 'star' }
export const shareIcon = ({ kind }: Pick<ShareRef, 'kind'>) => ICONS[kind]

export function shareHint(thing: SharedThing): string {
  if (thing.kind === 'seat') return t('team.share.hint.seat', { taken: thing.user_ids.length, count: thing.places ?? 0 })
  return t(`team.share.hint.${thing.kind}`)
}

/** What somebody types for a limit: 「40」 and 「40M」 are forty million, 「500k」 is five hundred thousand. */
export function tokensFrom(text: string): number | null {
  const found = /^\s*([\d.,]+)\s*([kKmM百万千]*)\s*$/.exec(text)
  if (!found) return null
  const value = Number.parseFloat(found[1]!.replace(/,/g, ''))
  if (!Number.isFinite(value) || value <= 0) return null
  return Math.round(value * (/^[k千]/i.test(found[2] ?? '') ? 1000 : 1_000_000))
}
