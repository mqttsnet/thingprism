import { nextTick, onBeforeUnmount, watch, type Ref } from 'vue'

/**
 * For what opens beside the page without covering it: the focus goes there when it opens, or when it shows
 * something else, so that whoever has no mouse is where the news is. Tab may leave again. Closing brings the
 * focus back to where it was.
 */
export function useVisit(root: Readonly<Ref<HTMLElement | null>>, active: Readonly<Ref<boolean>>, about: () => string): void {
  let from: HTMLElement | null = null

  async function go() {
    const at = document.activeElement
    if (root.value?.contains(at)) return
    if (at instanceof HTMLElement && at !== document.body) from = at
    await nextTick()
    root.value?.focus({ preventScroll: true })
  }

  function back() {
    const at = document.activeElement
    // Somebody has gone on already: they are not called back.
    if (from?.isConnected && (!at || at === document.body || root.value?.contains(at))) from.focus({ preventScroll: true })
    from = null
  }

  watch(active, (is) => (is ? void go() : back()), { immediate: true })
  watch(about, () => active.value && void go())
  onBeforeUnmount(() => active.value && back())
}
