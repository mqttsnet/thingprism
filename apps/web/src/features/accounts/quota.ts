import { vendor } from '@/providers/registry'
import type { QuotaKind } from '@/providers/vendor'
import { t } from '@/shared/i18n/text'
import { untilText } from '@/shared/lib/time'

import type { Account, QuotaWindow } from './api'

/** What is left of an account, in words. Unknown stays unknown: it is never 0. */
type WithQuota = Pick<Account, 'quota'>

export function windowLabel(provider: string, window: { kind: QuotaKind }, length: 'short' | 'long' = 'short'): string {
  return t(vendor(provider).quotaLabels?.[window.kind]?.[length] ?? `quota.${window.kind}.${length}`)
}

/** Windows of the whole account, in the order they run out; ones for a single model are left out. */
export function mainWindows({ quota }: WithQuota): QuotaWindow[] {
  const all = quota?.windows ?? []
  const general = all.filter((w) => ['', 'all', 'account'].includes(w.scope))
  return general.length ? general : all
}

/** The window people look at first: the shortest one with a number, else the first. */
export function leadWindow(account: WithQuota): QuotaWindow | undefined {
  const windows = mainWindows(account)
  return windows.find((w) => w.remaining != null) ?? windows[0]
}

/**
 * An API key: its vendor sets no quota and answers for as long as it is paid. That is no missing number, so
 * what it used today stands where the others say what is left. One whose vendor reports a balance has that.
 */
export const metered = (account: Pick<Account, 'kind' | 'quota'>): boolean => account.kind === 'api' && !mainWindows(account).length

/** The tightest known window, which decides whether the account can still be used. */
export function tightest(account: WithQuota): number | null {
  const known = mainWindows(account).flatMap((w) => (w.remaining == null ? [] : [w.remaining]))
  return known.length ? Math.min(...known) : null
}

export function windowValue(window: QuotaWindow | undefined): string {
  return window?.amount ?? (window?.remaining == null ? t('common.unknown') : `${window.remaining}%`)
}

/** 「剩余 81%」, 「余额 ¥67」, 「额度未知」. */
export function leftText(account: WithQuota): string {
  const window = leadWindow(account)
  if (window?.amount != null) return t('quota.balance', { amount: window.amount })
  return window?.remaining == null ? t('quota.unknown') : t('quota.left', { percent: window.remaining })
}

export function resetText(window: QuotaWindow | undefined, now: Date): string {
  return window?.resets_at ? t('quota.resets', { when: untilText(window.resets_at, now) }) : ''
}

/** Extra credit a vendor gives beside its window: 「额外 10 亿」. */
export function extraText(account: WithQuota): string {
  const lead = leadWindow(account)
  const extra = mainWindows(account).find((w) => w !== lead && w.kind === 'credits' && w.amount != null)
  return extra ? t('quota.extra', { amount: extra.amount! }) : ''
}

/** Why there is no newer reading, where nothing is wrong: it is told only while the tool is used, or when asked for. */
const HINTS: ReadonlySet<string> = new Set(['quota_when_used', 'quota_when_asked', 'quota_way_off'])
export const isQuotaHint = (reason: { code: string }) => HINTS.has(reason.code)
