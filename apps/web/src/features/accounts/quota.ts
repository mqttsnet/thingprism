import { vendor } from '@/providers/registry'
import type { QuotaKind } from '@/providers/vendor'
import { listText, t } from '@/shared/i18n/text'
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

/** An amount without a percentage: there is nothing to draw, and nothing that is unknown either. */
export const isAmount = (window: QuotaWindow): boolean => window.amount != null && window.remaining == null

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

/** 「可以重置 2 次 · 最早 3 天后过期」: what the vendor has given to fill the quota up at once. Empty when there is none. */
export function resetsText({ quota }: WithQuota, now: Date): string {
  const resets = quota?.resets
  if (!resets) return ''
  const count = t('quota.canReset', { count: resets.count })
  return resets.until ? `${count} · ${t(resets.count > 1 ? 'quota.firstLapses' : 'quota.lapses', { when: untilText(resets.until, now) })}` : count
}

/** Whoever still has this much of everything is told so before using a reset. */
const PLENTY = 50

/** What is asked before a reset is used: for whom, what is left now, and that it cannot be taken back. */
export function resetQuestion(account: Pick<Account, 'name' | 'provider' | 'quota'>, who: string, now: Date) {
  const windows = mainWindows(account).filter((w) => w.remaining != null)
  const left = tightest(account)
  const lines = [
    who,
    windows.length ? t('accounts.reset.left', { windows: listText(windows.map((w) => `${windowLabel(account.provider, w)} ${windowValue(w)}`)) }) : '',
    resetsText(account, now),
    left !== null && left >= PLENTY ? t('accounts.reset.plenty') : '',
    t('accounts.reset.forGood'),
  ]
  return { title: t('accounts.reset.title', { name: account.name }), description: lines.filter(Boolean).join('\n'), action: t('accounts.reset.use') }
}

/** Extra credit a vendor gives beside its window: 「额外 10 亿」. */
export function extraText(account: WithQuota): string {
  const lead = leadWindow(account)
  const extra = mainWindows(account).find((w) => w !== lead && w.kind === 'credits' && w.amount != null)
  return extra ? t('quota.extra', { amount: extra.amount! }) : ''
}

/** Why there is no newer reading, where nothing is wrong: it is told only while the tool is used, or when asked for. */
const HINTS: ReadonlySet<string> = new Set(['quota_when_used', 'quota_when_asked', 'quota_asked_lately', 'quota_way_off'])
export const isQuotaHint = (reason: { code: string }) => HINTS.has(reason.code)

const WINDOW_MS: Partial<Record<QuotaKind, number>> = {
  five_hour: 5 * 3600_000,
  day: 24 * 3600_000,
  week: 7 * 24 * 3600_000,
  month: 30 * 24 * 3600_000,
}

export type PaceKind = 'fast' | 'steady' | 'reserve'

/** Expected remaining % if quota is consumed evenly from window start to `resets_at`. */
export function expectedRemaining(window: Pick<QuotaWindow, 'kind' | 'resets_at'> | undefined, now: Date): number | null {
  if (!window?.resets_at) return null
  const span = WINDOW_MS[window.kind]
  if (!span) return null
  const leftMs = new Date(window.resets_at).getTime() - now.getTime()
  if (!Number.isFinite(leftMs) || leftMs <= 0 || leftMs > span) return null
  return Math.round((leftMs / span) * 100)
}

/** Compare actual remaining % against the even-use pace line (pure math over official readings). */
export function paceOf(
  window: Pick<QuotaWindow, 'kind' | 'remaining' | 'resets_at'> | undefined,
  now: Date,
): { expected: number; kind: PaceKind; diff: number } | null {
  if (!window || window.remaining == null) return null
  const expected = expectedRemaining(window, now)
  if (expected === null) return null
  const diff = window.remaining - expected
  const kind: PaceKind = diff <= -10 ? 'fast' : diff >= 10 ? 'reserve' : 'steady'
  return { expected, kind, diff }
}

export function paceText(window: Pick<QuotaWindow, 'kind' | 'remaining' | 'resets_at'> | undefined, now: Date): string {
  const pace = paceOf(window, now)
  return pace ? t(`quota.pace.${pace.kind}`) : ''
}

export type BurnProjection = { kind: 'exhausts'; at: string } | { kind: 'unused'; remaining: number }

/**
 * Deterministic projection from vendor-reported remaining % and reset time:
 * - If burning fast enough to hit 0% before reset, estimate when it runs out.
 * - If <20% of the window remains with >=40% quota unused, flag expiring unused allowance.
 */
export function burnProjection(
  window: Pick<QuotaWindow, 'kind' | 'remaining' | 'resets_at'> | undefined,
  now: Date,
): BurnProjection | null {
  if (!window?.resets_at || window.remaining == null) return null
  const span = WINDOW_MS[window.kind]
  if (!span) return null
  const leftMs = new Date(window.resets_at).getTime() - now.getTime()
  if (!Number.isFinite(leftMs) || leftMs <= 0 || leftMs > span) return null
  const elapsedMs = span - leftMs
  const used = 100 - window.remaining
  if (elapsedMs >= span * 0.1 && used >= 10 && window.remaining > 0) {
    const etaMs = (window.remaining / used) * elapsedMs
    if (etaMs < leftMs) {
      return { kind: 'exhausts', at: new Date(now.getTime() + etaMs).toISOString() }
    }
  }
  if (leftMs <= span * 0.2 && window.remaining >= 40) {
    return { kind: 'unused', remaining: window.remaining }
  }
  return null
}

export function projectionText(
  window: Pick<QuotaWindow, 'kind' | 'remaining' | 'resets_at'> | undefined,
  now: Date,
): string {
  const proj = burnProjection(window, now)
  if (!proj) return ''
  return proj.kind === 'exhausts'
    ? t('quota.projection.exhausts', { when: untilText(proj.at, now) })
    : t('quota.projection.unused', { percent: proj.remaining })
}

/** Whether a quota reading is stale or its last refresh failed with a real error. */
export function isStaleQuota(quota: Account['quota'] | null | undefined): boolean {
  if (!quota) return false
  return Boolean(quota.stale || (quota.error && !isQuotaHint(quota.error)))
}
