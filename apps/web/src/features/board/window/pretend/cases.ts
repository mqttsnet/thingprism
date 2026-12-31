import type { BoardAccount, BoardContent, BoardLook } from '../../content'
import { sampleContent } from '../../sample'

/** What can be the matter, to see how the board looks then: `?case=low`. */
type Change = (content: BoardContent, later: (minutes: number) => string) => Partial<BoardContent>

const first = (content: BoardContent, change: Partial<BoardAccount>): Partial<BoardContent> => ({ accounts: content.accounts.map((a, i) => (i ? a : { ...a, ...change })) })
const lead = (content: BoardContent, left: number) => content.accounts[0]!.quotas.map((q, i) => (i ? q : { ...q, left }))

export const CASES: Record<string, Change> = {
  low: (c) => first(c, { state: 'low', quotas: lead(c, 12) }),
  out: (c, later) => first(c, { state: 'out', quotas: lead(c, 0), back_at: later(40) }),
  signin: (c) => first(c, { state: 'signin' }),
  held: (c) => ({ ...first(c, { state: 'held' }), proxies: c.proxies.map((p) => ({ ...p, state: 'down', ms: null })) }),
  api: (c) => first(c, { quotas: [], amount: '¥67.20' }),
  metered: (c) => first(c, { quotas: [], used_today: 1_240_000 }),
  unknown: (c) => first(c, { quotas: [] }),
  one: (c) => ({ accounts: c.accounts.slice(0, 1), windows: c.windows.slice(1, 2), pools: [], proxies: [] }),
  empty: () => ({ accounts: [], in_use: [], windows: [], tokens: null, pools: [], proxies: [], gateway: null }),
  long: (c) => first(c, { name: 'A very long name of an account', use: 'and of a window that uses it' }),
}

export function pretendContent(language: BoardContent['language'], name: string | null): BoardContent {
  const now = new Date()
  const content = sampleContent(language, now)
  const later = (minutes: number) => new Date(now.getTime() + minutes * 60_000).toISOString()
  return { ...content, ...(name ? CASES[name]?.(content, later) : undefined) }
}

/** `?shape=pill&columns=3&clear=20`: every choice of the look by its name; `items` as `quota:m,tokens:s:bar`. */
export function pretendLook(look: BoardLook, query: URLSearchParams): BoardLook {
  const chosen: Record<string, unknown> = {}
  for (const [key, value] of query) {
    const now = look[key as keyof BoardLook]
    if (typeof now === 'number') chosen[key] = Number(value)
    if (typeof now === 'boolean') chosen[key] = value !== '0' && value !== 'false'
    if (typeof now === 'string') chosen[key] = value
  }
  const items = query.get('items')?.split(',').map((text, i) => {
    const [kind, size = 's', draw = 'ring'] = text.split(':')
    return { id: `i${i}`, kind, size, draw, of: 'auto' } as BoardLook['items'][number]
  })
  return { ...look, ...chosen, ...(items ? { items } : {}) }
}
