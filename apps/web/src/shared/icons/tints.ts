import { seenOn, themeSwatches } from '@/app/theme'
import { TINTS } from '@/assets/icons/tints'

/**
 * The colour that goes with a logo, kept beside the logos: whoever changes a drawing in assets/icons changes its
 * colour there. Each is moved as little as it takes to be seen on the surfaces of the theme.
 */
export interface Tint {
  light: string
  dark: string
}

/** For what brings no colour: our own icons, and a service nobody knows. */
const PLAIN = '#5B8DF0'

const made = new Map<string, Tint>()

/** `tint`: an icon's name, or a colour of one's own. */
export function tintOf(tint: string | null | undefined): Tint {
  const color = tint?.startsWith('#') ? tint : (TINTS[tint ?? ''] ?? PLAIN)
  let found = made.get(color)
  if (!found) {
    const on = (theme: 'light' | 'dark') => seenOn(color, [themeSwatches(theme).surface], theme === 'dark')
    made.set(color, (found = { light: on('light'), dark: on('dark') }))
  }
  return found
}
