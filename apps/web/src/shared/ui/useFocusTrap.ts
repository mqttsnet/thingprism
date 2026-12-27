import { nextTick, onBeforeUnmount, watch, type Ref } from 'vue'

const FOCUSABLE =
  'a[href], button:not(:disabled), input:not(:disabled), select:not(:disabled), textarea:not(:disabled), [tabindex]:not([tabindex="-1"])'

export function focusable(root: HTMLElement): HTMLElement[] {
  return [...root.querySelectorAll<HTMLElement>(FOCUSABLE)].filter((el) => !el.closest('[inert]'))
}

/** Those that hold the focus now; only the last one opened has a say. */
const holding: symbol[] = []

/**
 * While `active`, Tab stays inside `root`. Opening moves focus to `[data-autofocus]` or the root
 * itself, closing puts it back where it was.
 */
export function useFocusTrap(root: Readonly<Ref<HTMLElement | null>>, active: Readonly<Ref<boolean>>): void {
  const self = Symbol('trap')
  let before: HTMLElement | null = null
  let trapped = false

  function onKeydown(event: KeyboardEvent) {
    if (event.key !== 'Tab' || !root.value || holding.at(-1) !== self) return
    const list = focusable(root.value)
    const first = list[0]
    const last = list.at(-1)
    if (!first || !last) return
    const at = document.activeElement
    const leaving = event.shiftKey ? at === first || at === root.value : at === last
    if (leaving || !root.value.contains(at)) {
      event.preventDefault()
      ;(event.shiftKey ? last : first).focus()
    }
  }

  async function hold() {
    trapped = true
    holding.push(self)
    const at = document.activeElement
    before = at instanceof HTMLElement && at !== document.body ? at : null
    document.addEventListener('keydown', onKeydown)
    await nextTick()
    const target = root.value?.querySelector<HTMLElement>('[data-autofocus]') ?? root.value
    target?.focus({ preventScroll: true })
  }

  function release() {
    if (!trapped) return
    trapped = false
    holding.splice(holding.indexOf(self), 1)
    document.removeEventListener('keydown', onKeydown)
    if (before?.isConnected) before.focus({ preventScroll: true })
    before = null
  }

  watch(active, (is) => (is ? hold() : release()))
  if (active.value) void hold()
  onBeforeUnmount(release)
}
