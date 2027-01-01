import { ref, shallowRef } from 'vue'

import { levelOf } from './levels'

/**
 * Cards at the upper right for things that happened without the user: an account that runs low, an
 * address that changed, a notification. They wait for an answer, or leave after `seconds`.
 */
export interface NoticeAction {
  label: string
  run?: () => void
  /** What most people will want. */
  main?: boolean
}

export type Tint = 'wait' | 'good' | 'bad' | 'info'

/** Orange below twenty percent, red at nothing, as the system's own. */
export const tintOfLeft = (left: number): Tint => ({ fine: 'good', low: 'wait', out: 'bad' } as const)[levelOf(left)]

/** What a card shows, wherever it lies: on the page, in the bell, in the list (./NoticeCard.vue). */
export interface NoticeFace {
  /** Who it is about: the account, the window. */
  title: string
  /** Whose that is, or what: 「主力 · Claude」, 「代理」. */
  whose?: string
  /** One line: what happened and what comes next. */
  text?: string
  icon?: string
  /** A sign on this colour. Without it the icon is a logo on white. */
  tint?: Tint
  /** The colour of the account, as a dot at its logo. */
  dot?: string
  /** Percent left, drawn as a ring. */
  left?: number | null
}

export interface Notice extends NoticeFace {
  /** The same id replaces the card that is already there. */
  id: string
  actions?: readonly NoticeAction[]
  /** Leaves by itself after this long; without it, it stays until it is answered. */
  seconds?: number
  /** A press on the card itself. */
  open?: () => void
}

const LIMIT = 3
const timers = new Map<string, ReturnType<typeof setTimeout>>()

export const notices = shallowRef<readonly Notice[]>([])
/** True while something is open where the cards would lie on top of it: they wait until it is closed. */
export const noticesHeld = ref(false)

export function closeNotice(id: string): void {
  clearTimeout(timers.get(id))
  timers.delete(id)
  notices.value = notices.value.filter((n) => n.id !== id)
}

function count({ id, seconds }: Notice) {
  clearTimeout(timers.get(id))
  if (seconds) timers.set(id, setTimeout(() => closeNotice(id), seconds * 1000))
}

export function showNotice(notice: Notice): void {
  notices.value = [notice, ...notices.value.filter((n) => n.id !== notice.id)].slice(0, LIMIT)
  count(notice)
}

/** It stays while somebody is on it, with the pointer or the focus, and goes a while after they left. */
export function holdNotice(notice: Notice, held: boolean): void {
  clearTimeout(timers.get(notice.id))
  if (!held && notices.value.includes(notice)) count(notice)
}
