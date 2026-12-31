import { accountHex } from '@/app/accountColors'
import type { Account, Login, QuotaWindow } from '@/features/accounts/api'
import { leadWindow, mainWindows, metered } from '@/features/accounts/quota'
import { accountState, type AccountState, type StateContext } from '@/features/accounts/state'
import type { WebView } from '@/features/chat/api'
import type { Instance } from '@/features/instances/api'
import { accountsInUse, type AccountInUse } from '@/features/instances/inUse'
import { isBusy, isLive } from '@/features/instances/state'
import type { Source } from '@/features/overview/activity'
import { hoursOf } from '@/features/overview/statistics'
import type { Pool } from '@/features/pools/api'
import type { Proxy } from '@/features/proxies/api'
import { exitOf } from '@/features/proxies/state'
import { placeText } from '@/features/proxies/texts'
import type { Usage } from '@/features/usage/api'
import { vendor } from '@/providers/registry'
import { hasText, locale, t } from '@/shared/i18n/text'

import {
  BOARD_VERSION,
  type BoardAccount,
  type BoardAccountState,
  type BoardContent,
  type BoardGateway,
  type BoardPool,
  type BoardProxy,
  type BoardQuota,
  type BoardTokens,
  type BoardWindow,
} from './content'

/** The facts for the board, out of what the pages of the app ask for anyway (./useBoardFacts.ts). */

/** More than a board can show, and few enough for the shell to pass on. */
const MOST = { accounts: 40, windows: 12, pools: 12, members: 12, proxies: 20 }

export interface Facts {
  accounts: readonly Account[]
  /** By their own IDs and those of their sign-ins. */
  byId: ReadonlyMap<string, Account>
  windows: readonly Instance[]
  webViews: readonly WebView[]
  /** What happens in each window right now; null while nobody has said it. */
  sources: readonly Source[] | null
  pools: readonly Pool[]
  proxies: readonly Proxy[]
  usage: Usage | undefined
  /** Heard of since the usage was asked for. */
  extra: number
  minute: number | null
  gateway: BoardGateway | null
  context: StateContext
  icons: { vendor: (id: string) => string | undefined; tool: (id: string) => string | undefined; vendorName: (id: string) => string }
  /** Chosen for a card: they are there even when there are very many others. */
  chosen: ReadonlySet<string>
}

/** Everything but the time it was put together, so that two of them can be compared. */
export type FreshContent = Omit<BoardContent, 'at'>

export function boardContent(facts: Facts): FreshContent {
  const { context, windows, byId } = facts
  const mine = windows.filter((w) => w.mine && !w.theirs && isLive(w))
  const inUse = accountsInUse(mine, byId, facts.webViews)
  return {
    v: BOARD_VERSION,
    language: locale.value,
    low: context.lowPercent,
    accounts: ranked(facts, inUse).slice(0, MOST.accounts),
    in_use: byLastUse(inUse).map((entry) => entry.id),
    windows: windowsOf(mine, facts).slice(0, MOST.windows),
    tokens: tokensOf(facts),
    pools: chosenFirst(facts.pools, facts.chosen).slice(0, MOST.pools).map((pool) => poolOf(pool, byId)),
    proxies: chosenFirst(facts.proxies, facts.chosen).slice(0, MOST.proxies).map(proxyOf),
    gateway: facts.gateway,
  }
}

// ---------------------------------------------------------------- accounts

const STATES: Record<AccountState['code'], BoardAccountState> = {
  ok: 'ok',
  inside: 'ok',
  unknown: 'ok',
  low: 'low',
  used_up: 'out',
  cooldown: 'out',
  needs_login: 'signin',
  proxy_down: 'held',
  proxy_gone: 'held',
  exit_changed: 'held',
  paused: 'off',
  moved: 'off',
}

/**
 * Those in use, those chosen for a card, those with a quota, the others, those that are off. Among equals the order
 * of the list stays, so nothing on the board changes places because another account was used last.
 */
function ranked(facts: Facts, inUse: readonly AccountInUse[]): BoardAccount[] {
  const uses = new Map(inUse.map((entry) => [entry.id, entry]))
  const rank = (a: BoardAccount) => (uses.has(a.id) ? 0 : facts.chosen.has(a.id) ? 1 : a.state === 'off' ? 4 : a.quotas.length ? 2 : 3)
  return facts.accounts.map((account) => accountOf(account, uses.get(account.id), facts)).sort((a, b) => rank(a) - rank(b))
}

function accountOf(account: Account, use: AccountInUse | undefined, { context, icons, usage }: Facts): BoardAccount {
  const quota = use?.login.quota?.windows?.length ? use.login.quota : account.quota
  const state = accountState(account, context)
  const windows = mainWindows({ quota })
  const lead = leadWindow({ quota })
  return {
    id: account.id,
    name: account.name,
    vendor: icons.vendor(account.vendor_id) ?? 'users',
    vendor_name: icons.vendorName(account.vendor_id),
    color: accountHex(account.color, false),
    color_dark: accountHex(account.color, true),
    use: use?.windows[0]?.name ?? (use?.chatView ? t('board.inChat') : null),
    quotas: windows.filter((w) => w.remaining != null).map((w) => quotaOf(w, account.provider)),
    amount: lead?.amount ?? null,
    used_today: metered({ kind: account.kind, quota }) && usage ? usedBy(account.logins, usage) : null,
    proxy: account.proxy_id,
    state: STATES[state.code],
    back_at: state.code === 'cooldown' ? account.cooldown_until : state.code === 'used_up' ? backOf(windows) : null,
  }
}

function quotaOf(window: QuotaWindow, provider: string): BoardQuota {
  // Some vendors count in another way and call it their own.
  const own = vendor(provider).quotaLabels?.[window.kind]
  const say = (key: string | undefined, part: 'label' | 'title') => (key && hasText(key) ? t(key) : t(`board.quota.${window.kind}.${part}`))
  return { label: say(own?.short, 'label'), title: say(own?.short, 'title'), left: Math.min(100, Math.max(0, window.remaining!)), resets_at: window.resets_at ?? null }
}

/** It works again once the last of the used up windows has come back. */
function backOf(windows: readonly QuotaWindow[]): string | null {
  const times = windows.flatMap((w) => (w.remaining === 0 && w.resets_at ? [w.resets_at] : []))
  return times.sort((a, b) => new Date(b).getTime() - new Date(a).getTime())[0] ?? null
}

const usedBy = (logins: readonly Login[], usage: Usage) =>
  usage.by_account.filter((row) => logins.some((l) => l.account_id === row.id)).reduce((sum, row) => sum + row.total.total, 0)

/** By when one of their windows was last used; a chat, which does not say, comes after them. */
function byLastUse(inUse: readonly AccountInUse[]): AccountInUse[] {
  const at = ({ windows }: AccountInUse) => Math.max(0, ...windows.map((w) => new Date(w.last_used_at ?? w.started_at ?? 0).getTime()))
  return [...inUse].sort((a, b) => at(b) - at(a))
}

// ---------------------------------------------------------------- windows

const SOURCE_STATES: Record<Source['state'], BoardWindow['state']> = {
  waiting: 'waiting',
  busy: 'busy',
  opening: 'busy',
  switching: 'busy',
  idle: 'idle',
  open: 'idle',
  cut: 'idle',
  gone: 'idle',
}
const URGENT: Record<BoardWindow['state'], number> = { waiting: 0, busy: 1, idle: 2 }

function windowsOf(mine: readonly Instance[], { sources, byId, icons }: Facts): BoardWindow[] {
  return mine
    .map((window) => {
      const source = sources?.find((s) => s.kind === 'window' && s.id === window.id)
      const login = window.active_account_id ?? window.account_id
      return {
        id: window.id,
        name: window.name,
        vendor: icons.tool(window.provider) ?? 'run',
        account: (login && byId.get(login)?.id) || null,
        // That it waits is known at once from the window; whether it works or not only from its source.
        state: window.state === 'waiting' ? 'waiting' : isBusy(window) || !sources ? 'busy' : source ? SOURCE_STATES[source.state] : 'idle',
      } satisfies BoardWindow
    })
    .sort((a, b) => URGENT[a.state] - URGENT[b.state])
}

// ---------------------------------------------------------------- the rest

const chosenFirst = <T extends { id: string }>(list: readonly T[], chosen: ReadonlySet<string>): T[] =>
  [...list].sort((a, b) => Number(chosen.has(b.id)) - Number(chosen.has(a.id)))

function tokensOf({ usage, extra, minute, context }: Facts): BoardTokens | null {
  if (!usage) return null
  const hours = hoursOf(usage.hours, extra)
  const running = hours.findIndex((h) => h.state === 'now')
  return { today: usage.total.total + extra, minute, hours: hours.map((h) => h.tokens), hour: running < 0 ? context.now.getHours() : running }
}

function poolOf(pool: Pool, byId: Facts['byId']): BoardPool {
  const own = (login: string | null) => (login ? (byId.get(login)?.id ?? login) : null)
  return {
    id: pool.id,
    name: pool.name,
    left: pool.remaining,
    next: own(pool.pinned_account_id ?? pool.next_account_id),
    back_at: pool.next_account_id ? null : pool.earliest_return_at,
    members: pool.members.filter((m) => !m.paused).slice(0, MOST.members).map((m) => ({ id: own(m.account_id)!, left: m.remaining })),
  }
}

const PROXY_STATES: Record<Proxy['state'], BoardProxy['state']> = { ok: 'ok', down: 'down', changed: 'held', unknown: 'checking' }

function proxyOf(proxy: Proxy): BoardProxy {
  const exit = exitOf(proxy)
  return {
    id: proxy.id,
    name: proxy.name,
    country: exit?.country?.toLowerCase() ?? null,
    // The flag says the country; both names in English are too long for a small card.
    place: (exit && ((locale.value === 'en' && placeText({ ...exit, country: null })) || placeText(exit))) || null,
    ms: proxy.latency_ms,
    state: PROXY_STATES[proxy.state],
  }
}

