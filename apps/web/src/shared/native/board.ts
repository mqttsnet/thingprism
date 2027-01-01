import { currentShell, invokeDesktop } from './platform'

/**
 * The floating board and the glance under the tray icon, as the desktop app and our pages speak about them.
 * The shell passes text on; what is written in it is `features/board/content.ts`.
 *
 * - The main window fills them (`board_fill`) and hears what somebody chose there (`thingprism:board`).
 * - Their own two small windows (`board.html?part=board` and `?part=glance`) ask for the last one
 *   (`board_ready`), hear the next (`thingprism:board` too), say how large they are (`board_shape`), start a
 *   drag (`board_drag`) and pass on what was chosen (`board_do`).
 */
export interface BoardAbilities {
  /** A board of its own on the desktop. */
  board: boolean
  /** Hovering over the tray icon is heard. */
  glance: boolean
  /** The system's own glass lies under the cards; else the page draws them nearly solid. */
  glass: boolean
  /** The system's widgets are filled from the same facts. */
  widgets: boolean
  /** The board can let clicks through to what is under it. */
  click_through: boolean
  /** Percent or a ring beside the tray icon. */
  beside: boolean
}

/** Of one card, from the upper left corner of the window, in CSS pixels. */
export interface BoardPlace {
  /** Of the item, or `pill` and `peek`: a card that moves keeps its glass. */
  id: string
  x: number
  y: number
  w: number
  h: number
  /** Its corners. */
  r: number
}

/**
 * How large the window has to be, and where the glass goes. The window is larger than the cards by the room for
 * their shadow and the buttons above them: edges of the screen are measured at the cards.
 */
export interface BoardShape {
  width: number
  height: number
  cards: BoardPlace[]
}

/**
 * What was chosen on the board or in the glance. The shell brings our window up for `open`, `edit`, `account:…`
 * and `page:…` (a page by the name links have for it, `features/board/deeds.ts`), and passes every one of them on to the page there. `window:…` brings that window up instead.
 */
export type BoardDeed = 'open' | 'edit' | 'fold' | 'on' | 'off' | `window:${string}` | `account:${string}` | `page:${string}`

const EVENT = 'thingprism:board'

/** Whatever the shell says with this event, wherever it is heard. Returns the function that stops it. */
function onSaid(hear: (detail: unknown) => void): () => void {
  const listener = (event: Event) => hear((event as CustomEvent<unknown>).detail)
  globalThis.addEventListener(EVENT, listener)
  return () => globalThis.removeEventListener(EVENT, listener)
}

/** For the page in the main window. */
export const board = {
  /** Null where there is no board: a browser, or an older app. */
  read: async (): Promise<BoardAbilities | null> =>
    currentShell() === 'desktop' ? ((await invokeDesktop('board_state').catch(() => null)) as BoardAbilities | null) : null,
  /** `content` empty: signed out, nothing may be shown. */
  fill: (filling: { content: string; look: object; glance: object }) => invokeDesktop('board_fill', filling),
  onDeed: (hear: (what: BoardDeed) => void) =>
    onSaid((detail) => {
      // What comes from a page that is only shown: whoever acts on it looks the ID up first.
      const what = (detail as { what?: unknown } | null)?.what
      if (typeof what === 'string') hear(what as BoardDeed)
    }),
}

/** For the pages in the two small windows. */
export const boardWindow = {
  ready: () => invokeDesktop('board_ready'),
  onFilled: onSaid,
  shape: (shape: BoardShape) => invokeDesktop('board_shape', { ...shape }),
  /** Once the pointer has moved with the button down. The system moves the window then; `held` ends with it. */
  drag: () => invokeDesktop('board_drag'),
  /** Whether the pointer is over the cards or the buttons above them. */
  over: () => invokeDesktop('board_over'),
  do: (what: BoardDeed) => invokeDesktop('board_do', { what }),
}
