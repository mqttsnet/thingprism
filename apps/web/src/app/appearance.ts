import { defineStore } from 'pinia'
import { computed, ref } from 'vue'

export type AppearanceMode = 'auto' | 'light' | 'dark'

export const APPEARANCE_KEY = 'thingprism.appearance'

const NEXT: Record<AppearanceMode, AppearanceMode> = { auto: 'light', light: 'dark', dark: 'auto' }

export const APPEARANCE_LABELS: Record<AppearanceMode, string> = {
  auto: '跟随系统',
  light: '浅色',
  dark: '深色',
}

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

  const dark = computed(() => mode.value === 'dark' || (mode.value === 'auto' && systemDark.value))

  function cycle(): void {
    mode.value = NEXT[mode.value]
    if (mode.value === 'auto') globalThis.localStorage?.removeItem(APPEARANCE_KEY)
    else globalThis.localStorage?.setItem(APPEARANCE_KEY, mode.value)
  }

  return { mode, dark, cycle }
})
