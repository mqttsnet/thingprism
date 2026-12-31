import type { BoardDeed } from '@/shared/native/board'

import type { BoardContent, BoardItem, BoardKind } from '../content'
import { accountOf, nextReset } from './figures'

/** What each card is about, for the library, the inspector and the pill. Its texts are `board.kinds.<kind>`. */
export interface KindInfo {
  icon: string
  /** What one can choose for it. */
  of?: 'accounts' | 'pools' | 'proxies'
  /** Ring, bar or number, on a small card. */
  draws?: true
}

export const KINDS: Record<BoardKind, KindInfo> = {
  quota: { icon: 'users', of: 'accounts', draws: true },
  many: { icon: 'users' },
  tokens: { icon: 'chart' },
  work: { icon: 'run' },
  reset: { icon: 'clock' },
  pool: { icon: 'pool', of: 'pools' },
  proxy: { icon: 'globe', of: 'proxies' },
  gate: { icon: 'gate' },
}

/** Where a click on a card leads; null where the card has rows of its own to choose from, or nothing to show yet. */
export function deedOf(item: BoardItem, content: BoardContent, now: Date): BoardDeed | null {
  const account = (id: string | undefined): BoardDeed => (id ? `account:${id}` : 'page:accounts')
  switch (item.kind) {
    case 'quota':
      return account(accountOf(content, item.of)?.id)
    case 'reset':
      return account(nextReset(content, now)?.account.id)
    case 'many':
      return 'page:accounts'
    case 'tokens':
      return 'page:usage'
    case 'work':
      return item.size === 's' || !content.windows.length ? 'page:instances' : null
    case 'pool':
      return 'page:pools'
    case 'proxy':
      return 'page:proxies'
    case 'gate':
      return 'page:gateway'
  }
}
