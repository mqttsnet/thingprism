import { defineStore } from 'pinia'
import { computed, ref, watch } from 'vue'

import { useMedia } from '@/shared/lib/useMedia'

import { cssVariables, paletteOf } from '../theme'
import { CORNER_SCALE, DEFAULT_LOOK, isDefaultLook, LOOK_KEY, LOOK_OPTIONS, parseLook, writeLook, type Look } from './options'

function read(): string | null {
  try {
    return globalThis.localStorage?.getItem(LOOK_KEY) ?? null
  } catch {
    return null
  }
}

/**
 * How the interface looks on this device: what was chosen, together with what the system asks for.
 * The system wins where it is about access: less motion, no glass, more contrast.
 */
export const useLook = defineStore('look', () => {
  const look = ref<Look>(parseLook(read()))

  const systemDark = useMedia('(prefers-color-scheme: dark)')
  const systemStill = useMedia('(prefers-reduced-motion: reduce)')
  const systemSolid = useMedia('(prefers-reduced-transparency: reduce)')
  const moreContrast = useMedia('(prefers-contrast: more)')

  const dark = computed(() => look.value.theme === 'dark' || (look.value.theme === 'auto' && systemDark.value))
  const still = computed(() => systemStill.value || look.value.motion === 'less')
  const solid = computed(() => systemSolid.value || !look.value.glass)
  const palette = computed(() =>
    paletteOf({ dark: dark.value, accent: look.value.accent, tone: look.value.tone, moreContrast: moreContrast.value }),
  )

  watch(look, (next) => {
    try {
      globalThis.localStorage?.setItem(LOOK_KEY, writeLook(next))
    } catch {
      // Blocked storage: the choice lasts until the page is closed.
    }
  })

  function set<K extends keyof Look>(key: K, value: Look[K]) {
    look.value = { ...look.value, [key]: value }
  }

  /** One step larger or smaller, or as it came. */
  function resize(how: 'larger' | 'smaller' | 'normal') {
    const at = LOOK_OPTIONS.size.indexOf(look.value.size) + (how === 'larger' ? 1 : -1)
    const size = how === 'normal' ? DEFAULT_LOOK.size : LOOK_OPTIONS.size[at]
    if (size) set('size', size)
  }

  /** Back to how it came; answers what it was, to put it back. */
  function reset(): Look {
    const before = look.value
    look.value = { ...DEFAULT_LOOK }
    return before
  }

  /** Put all of it on the page: colours and sizes as variables, the rest as `data-*` for the styles. */
  function apply(root: HTMLElement) {
    const { rail, density, corners, size } = look.value
    root.style.colorScheme = dark.value ? 'dark' : 'light'
    // Every length in the styles is in rem (vite.config.ts), so this one number scales them all,
    // on top of the text size chosen in the browser.
    root.style.fontSize = `${size}%`
    root.style.setProperty('--tp-corner', String(CORNER_SCALE[corners]))
    for (const [name, value] of Object.entries(cssVariables(palette.value))) root.style.setProperty(name, value)
    Object.assign(root.dataset, {
      theme: dark.value ? 'dark' : 'light',
      rail,
      density,
      glass: solid.value ? 'off' : 'on',
      motion: still.value ? 'less' : 'full',
    })
  }

  return {
    look,
    dark,
    still,
    palette,
    isDefault: computed(() => isDefaultLook(look.value)),
    set,
    resize,
    reset,
    restore: (before: Look) => (look.value = before),
    apply,
  }
})
