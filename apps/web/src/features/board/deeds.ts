import type { BoardDeed } from '@/shared/native/board'

/**
 * The pages a click on the board, the glance or a widget leads to, by the names links have for them
 * (`thingprism://…` and `page:…` say the same), and the route behind each.
 */
export const PAGES = {
  overview: 'overview',
  accounts: 'accounts',
  usage: 'usage',
  work: 'instances',
  pools: 'pools',
  proxies: 'proxies',
  gateway: 'gateway',
  board: 'settings-board',
} as const

export type BoardTarget =
  | { kind: 'edit' | 'fold' | 'on' | 'off' }
  | { kind: 'window' | 'account'; id: string }
  | { kind: 'page'; route: (typeof PAGES)[keyof typeof PAGES] }

/** What a deed means for the page; null when there is nothing to do here (`open`), or it is not known. */
export function targetOf(what: BoardDeed): BoardTarget | null {
  if (what === 'edit' || what === 'fold' || what === 'on' || what === 'off') return { kind: what }
  const [, kind, name] = /^(window|account|page):(.+)$/.exec(what) ?? []
  if (kind === 'page') return Object.hasOwn(PAGES, name!) ? { kind, route: PAGES[name as keyof typeof PAGES] } : null
  return kind ? { kind: kind as 'window' | 'account', id: name! } : null
}
