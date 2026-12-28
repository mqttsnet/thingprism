import type { Account } from '@/features/accounts/api'
import { leadWindow, windowValue } from '@/features/accounts/quota'
import type { Instance } from '@/features/instances/api'
import { isLive, isOpen } from '@/features/instances/state'
import type { Todo } from '@/features/notifications/todo'
import type { Pool } from '@/features/pools/api'
import { reasonText } from '@/shared/i18n/reasons'
import { locale, t } from '@/shared/i18n/text'
import type { TrayContent, TrayRow } from '@/shared/native/desktop'

/**
 * What stands in the menu of the tray: what waits for somebody, the windows that are open and what their
 * accounts have left, and the pools to open another one with. Short, because it is looked at in passing.
 */
export interface TrayFacts {
  todos: readonly Todo[]
  windows: readonly Instance[]
  /** By the ID of each of their sign-ins. */
  accounts: ReadonlyMap<string, Pick<Account, 'name' | 'quota' | 'logins'>>
  pools: readonly Pool[]
  /** Programs send their requests through this computer. */
  gateway: boolean
}

const MOST = { todos: 5, windows: 8, pools: 8 }

/** A row's ID says what it is about: `todo:…`, `window:…`, `pool:…`. */
export type TrayTarget = { kind: 'todo' | 'window' | 'pool'; id: string }

export function trayTarget(row: string): TrayTarget | null {
  const [, kind, id] = /^(todo|window|pool):(.+)$/.exec(row) ?? []
  return kind && id ? { kind: kind as TrayTarget['kind'], id } : null
}

const parts = (...words: string[]) => words.filter(Boolean).join(' · ')
const heading = (label: string): TrayRow => ({ id: null, label })

function windowRow(window: Instance, accounts: TrayFacts['accounts']): TrayRow {
  const id = window.active_account_id ?? window.account_id ?? ''
  const account = accounts.get(id)
  const lead = account && leadWindow(account.logins.find((l) => l.account_id === id) ?? account)
  const left = !account ? '' : lead?.amount ? t('tray.balance', { amount: lead.amount }) : windowValue(lead)
  return { id: `window:${window.id}`, label: parts(window.name, account?.name ?? '', left) }
}

function poolRow(pool: Pool): TrayRow {
  if (!pool.next_account_id) return { id: null, label: t('tray.poolEmpty', { name: pool.name }) }
  return { id: `pool:${pool.id}`, label: parts(pool.name, pool.remaining == null ? t('common.unknown') : `${pool.remaining}%`) }
}

export function trayContent({ todos, windows, accounts, pools, gateway }: TrayFacts): TrayContent {
  // Windows of others in a team are theirs: they neither stand here nor keep this app from quitting.
  const mine = windows.filter((w) => w.mine)
  const open = mine.filter(isOpen).slice(0, MOST.windows)
  const startable = pools.filter((p) => p.use === 'launch' && p.provider && p.members.length).slice(0, MOST.pools)
  const live = mine.filter(isLive).length
  return {
    language: locale.value,
    groups: [
      todos.slice(0, MOST.todos).map((item) => ({ id: `todo:${item.id}`, label: reasonText(item.title) })),
      open.length ? [heading(t('tray.open')), ...open.map((w) => windowRow(w, accounts))] : [],
      startable.length ? [heading(t('tray.start')), ...startable.map(poolRow)] : [],
    ].filter((group) => group.length),
    quitting:
      live || gateway
        ? {
            title: t('tray.quit.title'),
            text: [live ? t('tray.quit.windows', { count: live }) : '', gateway ? t('tray.quit.gateway') : ''].filter(Boolean).join('\n'),
            yes: t('tray.quit.yes'),
            no: t('common.cancel'),
          }
        : null,
  }
}
