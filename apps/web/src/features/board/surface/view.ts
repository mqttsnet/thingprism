import { computed, inject, provide, type ComputedRef, type InjectionKey } from 'vue'

import type { BoardAccount, BoardContent } from '../content'
import type { Level } from './figures'

/**
 * Who draws the cards themselves: `blur` is our glass over what our own page shows, `native` the system's glass
 * under a clear window, where we draw only what is on a card, and `solid` a nearly solid card of ours.
 */
export type Material = 'blur' | 'native' | 'solid'

export interface BoardView {
  content: BoardContent
  now: Date
  dark: boolean
}

const KEY: InjectionKey<ComputedRef<BoardView>> = Symbol('board')

export function provideBoard(view: () => BoardView): void {
  provide(KEY, computed(view))
}

/** The facts for a card, and the time it counts down to. */
export function useBoardView() {
  const view = inject(KEY)
  if (!view) throw new Error('a card outside a board')
  /** The colour of an account's own, unless little is left. */
  const colour = (account: Pick<BoardAccount, 'color' | 'color_dark'>, level: Level = 'plain') =>
    level === 'plain' ? (view.value.dark ? account.color_dark : account.color) : level === 'low' ? 'var(--tp-board-low)' : 'var(--tp-board-out)'
  return { view, colour }
}
