import { ref, shallowRef } from 'vue'

/**
 * Cards at the upper right for things that happened without the user: an account that runs low, an
 * address that changed, a notification. They wait for an answer, or leave after `seconds`.
 */
export interface NoticeAction {
  label: string
  run?: () => void
  /** The dark one: what most people will want. */
  main?: boolean
}

export interface Notice {
  /** The same id replaces the card that is already there. */
  id: string
  title: string
  text?: string
  icon?: string
  actions?: readonly NoticeAction[]
  /** Leaves by itself after this long; without it, it stays until it is answered. */
  seconds?: number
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

export function showNotice(notice: Notice): void {
  clearTimeout(timers.get(notice.id))
  notices.value = [notice, ...notices.value.filter((n) => n.id !== notice.id)].slice(0, LIMIT)
  if (notice.seconds) timers.set(notice.id, setTimeout(() => closeNotice(notice.id), notice.seconds * 1000))
}
