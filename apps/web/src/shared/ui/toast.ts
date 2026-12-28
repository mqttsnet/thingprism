import { shallowRef } from 'vue'

import { t } from '../i18n/text'

/**
 * One line at the foot of the page that says what just happened, with at most one thing to do about
 * it. A new line replaces the old one.
 */
export interface ToastAction {
  label: string
  run: () => void
}

export interface Toast {
  id: number
  text: string
  tone: 'done' | 'plain' | 'error'
  action?: ToastAction
}

export const currentToast = shallowRef<Toast | null>(null)

/** Lines with something to press, and errors, stay longer: they have to be read first. */
const PLAIN_MS = 3400
const ACTION_MS = 6000

let nextId = 0
let timer: ReturnType<typeof setTimeout> | undefined
/** What the toast on screen still has to do when it goes, whatever makes it go. */
let onGone: (() => void) | undefined

function clear() {
  clearTimeout(timer)
  const gone = onGone
  onGone = undefined
  gone?.()
}

function show(toast: Omit<Toast, 'id'>, gone?: () => void) {
  clear()
  onGone = gone
  currentToast.value = { ...toast, id: ++nextId }
  timer = setTimeout(dismissToast, toast.action || toast.tone === 'error' ? ACTION_MS : PLAIN_MS)
}

/** It stays while somebody is on it, with the pointer or the focus, and goes a while after they left. */
export function holdToast(held: boolean): void {
  clearTimeout(timer)
  if (!held && currentToast.value) timer = setTimeout(dismissToast, PLAIN_MS)
}

export function dismissToast(): void {
  clear()
  currentToast.value = null
}

/** Something worked: 「已保存」. */
export const toastDone = (text: string, action?: ToastAction) => show({ text, tone: 'done', action })

/** Something to know, neither good nor bad. */
export const toastInfo = (text: string, action?: ToastAction) => show({ text, tone: 'plain', action })

export const toastError = (text: string, action?: ToastAction) => show({ text, tone: 'error', action })

/**
 * Removing something people can take back: the page has already hidden it, `commit` really removes it
 * once the line has gone, `undo` brings it back. Leaving the app counts as not taking it back.
 */
export function toastUndo(text: string, { commit, undo }: { commit: () => void; undo: () => void }): void {
  let decided = false
  const finish = (what: () => void) => () => {
    if (decided) return
    decided = true
    globalThis.removeEventListener('pagehide', done)
    what()
  }
  const done = finish(commit)
  const back = finish(undo)
  globalThis.addEventListener('pagehide', done)
  show(
    {
      text,
      tone: 'plain',
      action: {
        label: t('common.undo'),
        run: back,
      },
    },
    done,
  )
}
