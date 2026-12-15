import { darkPalette, lightPalette, type Palette } from '@/app/theme'

/**
 * Ionic's colours from the ThingPrism tokens (apps/web/src/app/theme.ts): coral for actions, cyan
 * for the current location, the same success, warning and error colours. Backgrounds, separators
 * and secondary text stay iOS system greys (theme.css). Each Ionic colour needs its RGB triple, a
 * contrast colour and slightly darker (shade) and lighter (tint) variants.
 */
type IonicColor = 'primary' | 'secondary' | 'tertiary' | 'success' | 'warning' | 'danger'

const COLORS: Record<IonicColor, keyof Palette> = {
  primary: 'primary',
  secondary: 'secondary',
  tertiary: 'info',
  success: 'success',
  warning: 'warning',
  danger: 'error',
}

function rgb(hex: string): [number, number, number] {
  const value = Number.parseInt(hex.replace('#', ''), 16)
  return [(value >> 16) & 255, (value >> 8) & 255, value & 255]
}

function mix(hex: string, toward: number, amount: number): string {
  const out = rgb(hex).map((c) => Math.round(c + (toward - c) * amount))
  return `#${out.map((c) => c.toString(16).padStart(2, '0')).join('')}`
}

/** Text on a colour: white, as on iOS tinted buttons, unless the colour is very light. */
export function contrast(hex: string): string {
  const [r, g, b] = rgb(hex).map((c) => {
    const s = c / 255
    return s <= 0.03928 ? s / 12.92 : ((s + 0.055) / 1.055) ** 2.4
  }) as [number, number, number]
  return 0.2126 * r + 0.7152 * g + 0.0722 * b > 0.6 ? '#000000' : '#ffffff'
}

export function ionicVariables(palette: Palette): Record<string, string> {
  const vars: Record<string, string> = {}
  for (const [name, token] of Object.entries(COLORS) as [IonicColor, keyof Palette][]) {
    const base = palette[token]
    const on = contrast(base)
    vars[`--ion-color-${name}`] = base
    vars[`--ion-color-${name}-rgb`] = rgb(base).join(', ')
    vars[`--ion-color-${name}-contrast`] = on
    vars[`--ion-color-${name}-contrast-rgb`] = rgb(on).join(', ')
    vars[`--ion-color-${name}-shade`] = mix(base, 0, 0.12)
    vars[`--ion-color-${name}-tint`] = mix(base, 255, 0.1)
  }
  return vars
}

/** Apply the light or dark colours to the page (and Ionic's dark palette class). */
export function applyTheme(dark: boolean, root: HTMLElement = document.documentElement): void {
  root.classList.toggle('ion-palette-dark', dark)
  root.style.colorScheme = dark ? 'dark' : 'light'
  const palette = dark ? darkPalette : lightPalette
  for (const [name, value] of Object.entries(ionicVariables(palette))) root.style.setProperty(name, value)
  // Behind the remote browser picture and photos.
  root.style.setProperty('--tp-media', palette.media)
  root.style.setProperty('--tp-on-media', palette.onMedia)
}
