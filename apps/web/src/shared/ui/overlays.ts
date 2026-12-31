import { computed, onBeforeUnmount, ref, shallowReactive, watch, type ComputedRef, type Ref } from 'vue'

/**
 * Everything that floats above the page (sheets, drawers, menus, popovers) registers here while it is
 * open, so Escape closes the topmost one only.
 */
export interface Overlay {
  close: () => void
}

const open = shallowReactive<Overlay[]>([])

/** How many overlays (sheets, drawers, menus, popovers) are currently open. */
export const overlayDepth: ComputedRef<number> = computed(() => open.length)

/** Whether something covers the page, or part of it. */
export const covered: ComputedRef<boolean> = computed(() => open.length > 0)

function onKeydown(event: KeyboardEvent) {
  if (event.key !== 'Escape' || event.defaultPrevented) return
  const top = open.at(-1)
  if (!top) return
  event.preventDefault()
  top.close()
}

function add(overlay: Overlay) {
  if (open.length === 0) globalThis.addEventListener('keydown', onKeydown)
  open.push(overlay)
}

function remove(overlay: Overlay) {
  const at = open.indexOf(overlay)
  if (at < 0) return
  open.splice(at, 1)
  if (open.length === 0) globalThis.removeEventListener('keydown', onKeydown)
}

/**
 * Register the caller while `shown` is true. Answers how many lay below when it opened: what opens later
 * lies above, whatever was put into the page first. It stays while the overlay leaves.
 */
export function useOverlay(shown: Readonly<Ref<boolean>>, close: () => void): Readonly<Ref<number>> {
  const overlay: Overlay = { close }
  const below = ref(0)
  function change(is: boolean) {
    if (!is) return remove(overlay)
    below.value = open.length
    add(overlay)
  }
  watch(shown, change, { immediate: true })
  onBeforeUnmount(() => remove(overlay))
  return below
}
