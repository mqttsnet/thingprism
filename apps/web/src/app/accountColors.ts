/**
 * The colour of an account: one of eight that stay apart for colour-blind eyes on light and dark (red
 * comes last, because it looks like an alarm), or a hue somebody chose. The server keeps `1`…`8` or `h0`…`h359`; how light and how strong a hue is
 * comes from here, so every choice can be seen on both grounds.
 */
export const ACCOUNT_COLORS = {
  light: ['#F47230', '#257DE0', '#008A17', '#6A4CE2', '#EE7FAC', '#F2A600', '#00B894', '#EC4647'],
  dark: ['#E76624', '#338CED', '#0AAC23', '#9887EF', '#E24D8B', '#D28E05', '#00A888', '#EB6263'],
} as const

/** Their hues, where the slider starts from. */
export const SLOT_HUES = [45, 257, 145, 285, 355, 80, 170, 25] as const
export const SLOTS = ['1', '2', '3', '4', '5', '6', '7', '8'] as const

const TONE = { light: { lightness: 0.61, chroma: 0.17 }, dark: { lightness: 0.7, chroma: 0.14 } }

/** OKLCH as `#RRGGBB`: canvases and mixing need numbers, not a CSS function. */
export function oklchHex(lightness: number, chroma: number, hue: number): string {
  const angle = (hue * Math.PI) / 180
  const a = chroma * Math.cos(angle)
  const b = chroma * Math.sin(angle)
  const l = (lightness + 0.3963377774 * a + 0.2158037573 * b) ** 3
  const m = (lightness - 0.1055613458 * a - 0.0638541728 * b) ** 3
  const s = (lightness - 0.0894841775 * a - 1.291485548 * b) ** 3
  const channel = (value: number) => {
    const gamma = value <= 0.0031308 ? 12.92 * value : 1.055 * value ** (1 / 2.4) - 0.055
    return Math.round(255 * Math.min(1, Math.max(0, gamma)))
      .toString(16)
      .padStart(2, '0')
  }
  return `#${channel(4.0767416621 * l - 3.3077115913 * m + 0.2309699292 * s)}${channel(-1.2684380046 * l + 2.6097574011 * m - 0.3413193965 * s)}${channel(-0.0041960863 * l - 0.7034186147 * m + 1.707614701 * s)}`.toUpperCase()
}

/** The hue of a chosen colour, or of one of the eight. */
export function hueOf(color: string): number {
  if (color.startsWith('h')) return Number(color.slice(1)) || 0
  return SLOT_HUES[Number(color) - 1] ?? SLOT_HUES[0]
}

/** What the server keeps as a colour in this theme; an unknown value is the first of the eight. */
export function accountHex(color: string | null | undefined, dark: boolean): string {
  const theme = dark ? 'dark' : 'light'
  if (color?.startsWith('h')) return oklchHex(TONE[theme].lightness, TONE[theme].chroma, hueOf(color))
  return ACCOUNT_COLORS[theme][Number(color) - 1] ?? ACCOUNT_COLORS[theme][0]
}
