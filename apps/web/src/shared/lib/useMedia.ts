import { onScopeDispose, ref, type Ref } from 'vue'

/** Whether a media query holds now, following the window. */
export function useMedia(query: string): Readonly<Ref<boolean>> {
  const media = globalThis.matchMedia?.(query)
  const matches = ref(media?.matches ?? false)
  const update = (event: MediaQueryListEvent) => (matches.value = event.matches)
  media?.addEventListener('change', update)
  onScopeDispose(() => media?.removeEventListener('change', update))
  return matches
}
