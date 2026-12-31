/**
 * What the floating board, the glance under the tray icon and the system's widgets show: one set of facts, made by
 * the page in the main window (./facts.ts) and handed on by the desktop app as it is. Whoever reads it ignores
 * what it does not know, so a field can be added; when the meaning of one changes, `v` goes up.
 *
 * There are no keys, addresses, e-mail addresses or paths in it: names people gave, and numbers. A time is a time,
 * never "in 40 minutes": each surface counts down by itself.
 */
export const BOARD_VERSION = 1

/** The most the shell passes on, in bytes, and the most cards. */
export const MOST_BYTES = 64 * 1024
export const MOST_ITEMS = 24

export interface BoardContent {
  v: typeof BOARD_VERSION
  language: 'zh-CN' | 'en'
  /** When these facts were put together. */
  at: string
  /** Less than this many percent is little (a setting of the workspace). 0 is used up. */
  low: number
  /** Those in use first, then those with a quota, then the others. Paused ones are here only to be named. */
  accounts: BoardAccount[]
  /** IDs of accounts, the one used last first. */
  in_use: string[]
  /** One's own, while they are open: those that wait first. */
  windows: BoardWindow[]
  /** Null: not known, or not for this person. The same for `gateway`. */
  tokens: BoardTokens | null
  pools: BoardPool[]
  proxies: BoardProxy[]
  gateway: BoardGateway | null
}

export interface BoardAccount {
  id: string
  name: string
  /** The icon of its vendor (assets/icons), and what the vendor is called. */
  vendor: string
  vendor_name: string
  /** The colour somebody gave it, as it is seen on light and on dark: `#RRGGBB`. */
  color: string
  color_dark: string
  /** The window that uses it. */
  use: string | null
  /**
   * The one that runs out first, then the longer ones. Empty: it has none, or nobody knows it. Where there is room
   * for one number it is the first, or the tightest as soon as less than `low` is left of that.
   */
  quotas: BoardQuota[]
  /** What an API account still has, as text: 「¥67.20」. */
  amount: string | null
  /** Tokens of today, of an account that is only counted; else null. */
  used_today: number | null
  proxy: string | null
  state: BoardAccountState
  /** When it can be used again, while it is used up or rests. */
  back_at: string | null
}

/**
 * `low` and `out`: nearly and wholly used up. `signin`: somebody has to sign in again. `held`: its proxy is down or
 * leads elsewhere, so nothing starts. `off`: somebody turned it off.
 */
export type BoardAccountState = 'ok' | 'low' | 'out' | 'signin' | 'held' | 'off'

export interface BoardQuota {
  /** Beside a number: 「5 小时」. */
  label: string
  /** By itself: 「5 小时额度」. */
  title: string
  /** Percent, 0 to 100. */
  left: number
  resets_at: string | null
}

export interface BoardWindow {
  id: string
  name: string
  vendor: string
  account: string | null
  state: 'busy' | 'waiting' | 'idle'
}

export interface BoardTokens {
  today: number
  /** Of the last minute; null while nobody listens. */
  minute: number | null
  /** The 24 hours of today where this computer is; `hour` is the one that runs. */
  hours: number[]
  hour: number
}

export interface BoardPool {
  id: string
  name: string
  left: number | null
  /** The account it takes next; null: none can be used. */
  next: string | null
  /** When the first of them comes back, while none can be used. */
  back_at: string | null
  members: { id: string; left: number | null }[]
}

export interface BoardProxy {
  id: string
  name: string
  /** Of the country, lower case: `us`. */
  country: string | null
  /** 「美国 · 洛杉矶」. */
  place: string | null
  ms: number | null
  /** `held`: it leads elsewhere than before, and waits for somebody to agree. */
  state: 'ok' | 'down' | 'held' | 'checking'
}

export interface BoardGateway {
  /** Requests of other programs today, and hour by hour as far as known. */
  today: number
  hours: number[]
}

// ---------------------------------------------------------------- what somebody chose

export const BOARD_SIZES = ['s', 'm', 'l'] as const
export type BoardSize = (typeof BOARD_SIZES)[number]

/** What can stand on the board, and in which sizes; the first is the one it starts with. */
export const BOARD_KINDS = {
  quota: ['s', 'm'],
  many: ['m', 'l'],
  tokens: ['s', 'm'],
  work: ['s', 'm'],
  reset: ['s'],
  pool: ['s'],
  proxy: ['s'],
  gate: ['s'],
} as const satisfies Record<string, readonly BoardSize[]>
export type BoardKind = keyof typeof BOARD_KINDS

/** How an account's quota is drawn on a small card. */
export const BOARD_DRAWS = ['ring', 'bar', 'number'] as const
export type BoardDraw = (typeof BOARD_DRAWS)[number]

/** The one in use, whichever that is at the moment. */
export const AUTO = 'auto'

export interface BoardItem {
  id: string
  kind: BoardKind
  size: BoardSize
  /** Which account, pool or proxy it is about: its ID, or `auto`. */
  of: string
  draw: BoardDraw
}

export interface BoardLook {
  on: boolean
  shape: 'board' | 'pill'
  columns: 1 | 2 | 3 | 4
  /** Percent, 70 to 130. */
  size: number
  /** How much shows through, 0 to 90 percent. */
  clear: number
  colour: 'auto' | 'light' | 'dark'
  top: boolean
  hide_in_full_screen: boolean
  click_through: boolean
  /** Less motion was chosen in the app; its windows on the desktop cannot see that. */
  still: boolean
  items: BoardItem[]
}

/** The tray icon. */
export interface BoardGlance {
  /** Hovering over it shows what is left. */
  hover: boolean
  beside: 'none' | 'percent' | 'ring'
  /** Of the account in use; null: there is none, or its quota is not known. */
  percent: number | null
  low: boolean
  tooltip: string
}

/** What the shell gives the two small windows: with `board_ready`, and with `thingprism:board` when it changed. */
export interface BoardMessage {
  /** Null: nothing may be shown. */
  content: BoardContent | null
  look: BoardLook
  glance: BoardGlance
  /** The system's glass lies under every card, with its edge, tint and shadow; else the page draws the cards. */
  glass: boolean
  /** The glance: a click keeps it open, with its two buttons. */
  pinned: boolean
  /** The board: somebody drags it. */
  held: boolean
  /** The corner the board hangs on. It stays where it is when the board gets larger or smaller. */
  side: BoardSide
}

export interface BoardSide {
  x: 'left' | 'right'
  y: 'top' | 'bottom'
}

/** The facts, when they are of a version this page can read. */
export const readable = (content: BoardContent | null | undefined): BoardContent | null => (content?.v === BOARD_VERSION ? content : null)
