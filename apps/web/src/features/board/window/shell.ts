import { boardWindow, type BoardDeed, type BoardShape } from '@/shared/native/board'

import type { BoardMessage } from '../content'

/** What the two windows need of whoever shows them: the desktop app, or the stand-in for a browser (./pretend). */
export interface BoardShell {
  ready: () => Promise<BoardMessage | null>
  onFilled: (hear: (message: BoardMessage) => void) => () => void
  shape: (shape: BoardShape) => void
  drag: (event: PointerEvent) => void
  /** Whether the pointer is over the board, whatever the page has heard. */
  over: () => Promise<boolean>
  do: (what: BoardDeed) => void
}

/** The page has nowhere to say that something went wrong, and nothing in it depends on the answer. */
const quietly = (work: Promise<unknown>) => void work.catch(() => undefined)

export const desktopShell: BoardShell = {
  ready: () => boardWindow.ready().then((message) => (message ?? null) as BoardMessage | null).catch(() => null),
  onFilled: (hear) => boardWindow.onFilled((message) => message && hear(message as BoardMessage)),
  shape: (shape) => quietly(boardWindow.shape(shape)),
  drag: () => quietly(boardWindow.drag()),
  over: () => boardWindow.over().then((over) => over === true).catch(() => false),
  do: (what) => quietly(boardWindow.do(what)),
}
