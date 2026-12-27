import { defineStore } from 'pinia'
import { computed, ref } from 'vue'

export type AppearanceMode = 'auto' | 'light' | 'dark'

export const APPEARANCE_KEY = 'thingprism.appearance'

function stored(): AppearanceMode {
  const value = globalThis.localStorage?.getItem(APPEARANCE_KEY)
  return value === 'light' || value === 'dark' ? value : 'auto'
}

/** Light, dark, or follow the operating system. The choice is kept per browser. */
export const useAppearance = defineStore('appearance', () => {
  const mode = ref<AppearanceMode>(stored())

  const media = globalThis.matchMedia?.('(prefers-color-scheme: dark)')
  const systemDark = ref(media?.matches ?? false)
  media?.addEventListener('change', (event) => {
    systemDark.value = event.matches
  })

  const contrast = globalThis.matchMedia?.('(prefers-contrast: more)')
  /** The system was asked for more contrast. */
  const moreContrast = ref(contrast?.matches ?? false)
  contrast?.addEventListener('change', (event) => {
    moreContrast.value = event.matches
  })

  const dark = computed(() => mode.value === 'dark' || (mode.value === 'auto' && systemDark.value))

  function set(next: AppearanceMode): void {
    mode.value = next
    if (next === 'auto') globalThis.localStorage?.removeItem(APPEARANCE_KEY)
    else globalThis.localStorage?.setItem(APPEARANCE_KEY, next)
  }

  return { mode, dark, moreContrast, set }
})
