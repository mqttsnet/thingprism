import { onBeforeUnmount, onMounted, shallowRef, watch, type Ref } from 'vue'

export interface Box {
  width: number
  height: number
}

/**
 * How much room an element has, in the px the styles are written in: a larger text size on the page is
 * already taken out. `null` until it is known.
 */
export function useBox(element: () => Element | null | undefined): Readonly<Ref<Box | null>> {
  const box = shallowRef<Box | null>(null)
  let observer: ResizeObserver | undefined

  onMounted(() => {
    if (!globalThis.ResizeObserver) return
    observer = new ResizeObserver(([entry]) => {
      if (!entry) return
      const unit = parseFloat(getComputedStyle(document.documentElement).fontSize) / 16 || 1
      const [width, height] = [entry.contentRect.width / unit, entry.contentRect.height / unit]
      if (width !== box.value?.width || height !== box.value?.height) box.value = { width, height }
    })
    watch(element, (now, before) => (before && observer?.unobserve(before), now && observer?.observe(now)), { immediate: true, flush: 'post' })
  })
  onBeforeUnmount(() => observer?.disconnect())
  return box
}
