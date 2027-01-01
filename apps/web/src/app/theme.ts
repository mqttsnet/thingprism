/**
 * Design tokens, the only place colours are defined. Coral is the action colour (one filled button a
 * page), cyan marks where you are and what is on, colour in a list means state. Components read them as
 * `--tp-*` CSS variables (`cssVariables`).
 * Sizes and motion, which do not change with the theme, are in ./styles/tokens.css.
 */
export interface Palette {
  /** Filled action buttons, and the text on them (dark on coral reads better than white). */
  primary: string
  primaryHover: string
  primaryPressed: string
  onPrimary: string
  /** Where you are, what is on, focus. */
  secondary: string
  /** Around what has the focus: `secondary`, strong enough to be seen. */
  focus: string
  success: string
  /** The same as fills: dots, rings and bars. Softer than the words beside them. */
  successFill: string
  /** Warnings as text, and as a fill (dots, bars). */
  warning: string
  warningFill: string
  error: string
  errorFill: string
  info: string
  /**
   * What a notification is about, in the colours of the system's own: something waits, went well, is broken, or
   * is only to be known. `answer` is the button under it: the same blue, as deep as its white words need.
   */
  tintWait: string
  tintGood: string
  tintBad: string
  tintInfo: string
  answer: string
  /** The white panel pages are written on, two steps of grey on it, and hairlines. */
  surface: string
  soft: string
  softStrong: string
  border: string
  track: string
  text: string
  textMuted: string
  textFaint: string
  /** Knob of a switch, and the number on the amber badge: the same in light and dark. */
  knob: string
  badgeText: string
  /** The window around the panel: wallpaper and the glass on it. */
  wallpaper: string
  frame: string
  page: string
  raisedShadow: string
  popShadow: string
  drawerShadow: string
  veil: string
  /** The beam of the prism before and at the glass, and the strength of the sheen on it. */
  beam: string
  beamEnd: string
  sheen: string
  /** Backdrop behind a remote screen, and text over it. */
  media: string
  onMedia: string
}

/** Colours that tell pools, accounts and vendors apart, in order of use. */
export const HUES = ['#FB9678', '#F0B440', '#38B98C', '#03BFD0', '#5B8DF0', '#9B7DF0', '#E879A8'] as const

/** The colours of the prism on the overview; the same in light and dark. */
export const PRISM = {
  coral: '#FB9678',
  violet: '#9B7DF0',
  lilac: '#B79BF5',
  cyan: '#03C9D7',
  glow: '#FFD9CC',
  letter: '#F47C59',
  light: '#FFFFFF',
} as const

/** Lines and light on the overview's canvas, which cannot read CSS variables cheaply. */
export const FLOW = {
  /** A line that belongs to nobody. */
  line: { light: '#8A92A8', dark: '#C9D0E4' },
  refused: '#F0A63A',
  light: '#FFFFFF',
  ink: '#11142D',
} as const

/** A code for a camera, the pictures of notifications, and other things that look like paper in every theme. */
export const PAPER = { ink: '#11142D', light: '#FFFFFF', track: '#E6E8ED' } as const

/**
 * What floats on the desktop, beside the system's own widgets and in its colours: orange for little, red for
 * nothing left. It can be dark while the rest of the app is light, so it brings its colours along
 * (`boardVariables`). `ground` is a triple, because how much shows through it is chosen.
 */
export interface BoardPalette {
  ground: string
  ink: string
  muted: string
  track: string
  low: string
  lowText: string
  out: string
  outText: string
  /** The curve of the day, and the hour that runs in it. */
  curve: string
  now: string
  /** Around a card, and the light on its edge. */
  edge: string
  shine: string
  shadow: string
  /** Under the board in the settings, where there is no desktop to see. */
  wall: string
}

const boardLight: BoardPalette = {
  ground: '255, 255, 255',
  ink: '#11142D',
  muted: '#5B616E',
  track: 'rgba(17, 20, 45, 0.1)',
  low: '#FF9500',
  lowText: '#8F5200',
  out: '#FF3B30',
  outText: '#C0271E',
  curve: '#30B0C7',
  now: '#007AFF',
  edge: 'rgba(17, 20, 45, 0.1)',
  shine: 'linear-gradient(135deg, rgba(255, 255, 255, 0.95), rgba(255, 255, 255, 0.12) 32%, rgba(255, 255, 255, 0.05) 66%, rgba(255, 255, 255, 0.7))',
  shadow: '0 18px 50px -14px rgba(17, 20, 45, 0.34)',
  wall: 'radial-gradient(60% 70% at 12% 8%, #FFC4AE, transparent 70%), radial-gradient(55% 75% at 92% 88%, #8FE5EA, transparent 70%), radial-gradient(60% 70% at 85% 12%, #C9B8FA, transparent 72%), #DDE3F4',
}

const boardDark: BoardPalette = {
  ground: '32, 34, 44',
  ink: '#F1F2F7',
  muted: '#B4B9C6',
  track: 'rgba(255, 255, 255, 0.14)',
  low: '#FF9F0A',
  lowText: '#F2B658',
  out: '#FF453A',
  outText: '#FF8A82',
  curve: '#40CBE0',
  now: '#0A84FF',
  edge: 'rgba(255, 255, 255, 0.13)',
  shine: 'linear-gradient(135deg, rgba(255, 255, 255, 0.4), rgba(255, 255, 255, 0.05) 32%, rgba(255, 255, 255, 0.02) 66%, rgba(255, 255, 255, 0.3))',
  shadow: '0 18px 50px -14px rgba(0, 0, 0, 0.6)',
  wall: 'radial-gradient(60% 70% at 12% 8%, #6B3A35, transparent 70%), radial-gradient(55% 75% at 92% 88%, #12585F, transparent 70%), radial-gradient(60% 70% at 85% 12%, #43367A, transparent 72%), #161826',
}

export function boardPalette(dark: boolean, moreContrast = false): BoardPalette {
  const palette = dark ? boardDark : boardLight
  return moreContrast ? { ...palette, muted: palette.ink, edge: palette.ink } : palette
}

/** The same as CSS custom properties, for the element the cards lie in. */
export function boardVariables(p: BoardPalette): Record<string, string> {
  return {
    '--tp-board-ground': p.ground,
    '--tp-board-ink': p.ink,
    '--tp-board-muted': p.muted,
    '--tp-board-track': p.track,
    '--tp-board-low': p.low,
    '--tp-board-low-text': p.lowText,
    '--tp-board-out': p.out,
    '--tp-board-out-text': p.outText,
    '--tp-board-curve': p.curve,
    '--tp-board-now': p.now,
    '--tp-board-edge': p.edge,
    '--tp-board-shine': p.shine,
    '--tp-board-shadow': p.shadow,
    '--tp-board-wall': p.wall,
  }
}

/** From risky to clean, left to right on the scale of an address's quality. */
export const QUALITY_SCALE = ['#E2574C', '#F0A63A', '#8CC152', '#1FA97A'] as const

/** Everything that does not change with the accent and the tone. */
type Ground = Omit<Palette, 'primary' | 'primaryHover' | 'primaryPressed' | 'onPrimary' | 'secondary' | 'focus' | 'wallpaper' | 'page'>

const lightPalette: Ground = {
  success: '#119A75',
  successFill: '#2FB98F',
  warning: '#9E5B00',
  warningFill: '#F0A63A',
  error: '#BE3D3D',
  errorFill: '#E2574C',
  info: '#326ABE',
  tintWait: '#FF9500',
  tintGood: '#34C759',
  tintBad: '#FF3B30',
  tintInfo: '#007AFF',
  answer: '#0070EB',
  surface: '#FFFFFF',
  soft: '#F4F5F7',
  softStrong: '#ECEEF1',
  border: '#E8EAEE',
  track: '#EEF0F3',
  text: '#11142D',
  textMuted: '#616774',
  textFaint: '#838893',
  knob: '#FFFFFF',
  badgeText: '#2B1B00',
  frame: 'rgba(255, 255, 255, 0.58)',
  raisedShadow: '0 1px 4px rgba(17, 20, 45, 0.1)',
  popShadow: '0 18px 50px -14px rgba(17, 20, 45, 0.32), 0 0 0 1px rgba(17, 20, 45, 0.06)',
  drawerShadow: '-24px 0 50px -30px rgba(17, 20, 45, 0.45)',
  veil: 'rgba(17, 20, 45, 0.22)',
  beam: '#FFB199',
  beamEnd: '#B79BF5',
  sheen: '0.8',
  media: '#16181D',
  onMedia: '#FFFFFF',
}

const darkPalette: Ground = {
  ...lightPalette,
  success: '#3CCBA0',
  successFill: '#3CCBA0',
  warning: '#F2B84B',
  error: '#FF7B72',
  errorFill: '#FF6B61',
  info: '#79A9FF',
  tintWait: '#FF9F0A',
  tintGood: '#30D158',
  tintBad: '#FF453A',
  tintInfo: '#0A84FF',
  answer: '#0B72E7',
  surface: '#171A25',
  soft: '#202432',
  softStrong: '#2A2F40',
  border: '#282C3B',
  track: '#262B3A',
  text: '#EFF1F7',
  textMuted: '#9AA1B4',
  textFaint: '#72798B',
  frame: 'rgba(32, 36, 50, 0.55)',
  raisedShadow: '0 1px 4px rgba(0, 0, 0, 0.35)',
  popShadow: '0 18px 50px -14px #000000, 0 0 0 1px rgba(255, 255, 255, 0.09)',
  drawerShadow: '-24px 0 50px -30px #000000',
  veil: 'rgba(0, 0, 0, 0.45)',
  beam: '#FFFFFF',
  beamEnd: '#FFFFFF',
  sheen: '0.28',
}

/**
 * Accents people can choose: the filled button with the text on it, and the colour of where you are.
 * State colours, quota bars, the hues of pools and the prism stay as they are.
 */
interface AccentColors {
  primary: string
  onPrimary: string
  secondary: string
}

const plain = (primary: string, onPrimary: string, secondary: string) => ({
  light: { primary, onPrimary, secondary },
  dark: { primary, onPrimary, secondary },
})

export const ACCENTS = {
  coral: plain('#FB9678', '#11142D', '#03C9D7'),
  amber: plain('#F0B440', '#11142D', '#F0B440'),
  green: plain('#0F8461', '#FFFFFF', '#1FA97A'),
  cyan: plain('#03BFD0', '#11142D', '#03BFD0'),
  blue: plain('#2F6BE0', '#FFFFFF', '#5B8DF0'),
  violet: plain('#7553E8', '#FFFFFF', '#9B7DF0'),
  rose: plain('#C93A7C', '#FFFFFF', '#E879A8'),
  ink: {
    light: { primary: '#11142D', onPrimary: '#FFFFFF', secondary: '#4A5060' },
    dark: { primary: '#EFF1F7', onPrimary: '#11142D', secondary: '#9AA1B4' },
  },
} satisfies Record<string, { light: AccentColors; dark: AccentColors }>

export type Accent = keyof typeof ACCENTS

/** The wallpaper around the panel: two lights in the corners, and what they shine on. */
interface Wallpaper {
  lights: readonly [string, string] | null
  base: string
}

export const TONES = {
  prism: { light: { lights: ['#FFE9E1', '#D5F3F6'], base: '#E9ECF1' }, dark: { lights: ['#2A1D22', '#0E2A31'], base: '#0B0D14' } },
  warm: { light: { lights: ['#FFE4D3', '#FFF1D6'], base: '#F3EEE9' }, dark: { lights: ['#2C1E18', '#2A2413'], base: '#110D0B' } },
  cool: { light: { lights: ['#DCE8FF', '#DDF4F6'], base: '#E6EBF3' }, dark: { lights: ['#16203A', '#0E2A31'], base: '#090D16' } },
  dusk: { light: { lights: ['#EFE3FF', '#FFE3EE'], base: '#ECEAF3' }, dark: { lights: ['#231A38', '#2C1826'], base: '#0E0B15' } },
  plain: { light: { lights: null, base: '#ECEEF1' }, dark: { lights: null, base: '#0D0F15' } },
} satisfies Record<string, { light: Wallpaper; dark: Wallpaper }>

export type Tone = keyof typeof TONES

export function wallpaperOf(tone: Tone, dark: boolean): string {
  const { lights, base }: Wallpaper = TONES[tone][dark ? 'dark' : 'light']
  if (!lights) return base
  const [upper, lower] = lights
  return `radial-gradient(60% 70% at 12% 8%, ${upper} 0, transparent 70%), radial-gradient(55% 60% at 92% 88%, ${lower} 0, transparent 70%), ${base}`
}

/** What a window is made of in each theme, for the small pictures of 设置 → 外观. */
export function themeSwatches(theme: 'light' | 'dark'): { page: string; surface: string; line: string } {
  const { surface, softStrong } = theme === 'dark' ? darkPalette : lightPalette
  return { page: TONES.prism[theme].base, surface, line: theme === 'dark' ? softStrong : shade(softStrong, -0.05) }
}

/** `color` moved towards white (a positive amount) or black. */
export function shade(color: string, amount: number): string {
  const to = amount > 0 ? 255 : 0
  const channels = [1, 3, 5].map((at) => {
    const value = parseInt(color.slice(at, at + 2), 16)
    return Math.round(value + (to - value) * Math.abs(amount))
      .toString(16)
      .padStart(2, '0')
  })
  return `#${channels.join('').toUpperCase()}`
}

/** How bright a colour is to the eye, 0 to 1 (WCAG 2). */
function luminance(color: string): number {
  const [r, g, b] = [1, 3, 5].map((at) => {
    const value = parseInt(color.slice(at, at + 2), 16) / 255
    return value <= 0.03928 ? value / 12.92 : ((value + 0.055) / 1.055) ** 2.4
  }) as [number, number, number]
  return 0.2126 * r + 0.7152 * g + 0.0722 * b
}

/** The contrast of two colours, 1 to 21: words need 4.5, signs and the edge of what has the focus 3. */
export function contrast(a: string, b: string): number {
  const [bright, dim] = [luminance(a), luminance(b)].sort((x, y) => y - x) as [number, number]
  return (bright + 0.05) / (dim + 0.05)
}

const SIGN = 3.05

/** The same colour, darker or lighter by as little as it takes to be seen on all of these. */
export function seenOn(color: string, grounds: readonly string[], dark: boolean): string {
  for (let amount = 0; amount < 1; amount += 0.01) {
    const now = shade(color, dark ? amount : -amount)
    if (grounds.every((ground) => contrast(now, ground) >= SIGN)) return now
  }
  return dark ? '#FFFFFF' : '#000000'
}

export interface PaletteChoice {
  dark: boolean
  accent: Accent
  tone: Tone
  /** The system was asked for more contrast. */
  moreContrast: boolean
}

export function paletteOf({ dark, accent, tone, moreContrast }: PaletteChoice): Palette {
  const theme = dark ? 'dark' : 'light'
  const colors: AccentColors = ACCENTS[accent][theme]
  const strong = dark
    ? { textMuted: '#C6CBD8', textFaint: '#9AA1B4', border: '#5A6177' }
    : { textMuted: '#4A5060', textFaint: '#6B7282', border: '#B9BECA' }
  const grounds = dark ? darkPalette : lightPalette
  return {
    ...grounds,
    ...colors,
    // White words need the darker of the two.
    primaryHover: shade(colors.primary, colors.onPrimary === '#FFFFFF' ? -0.1 : 0.12),
    focus: seenOn(colors.secondary, [grounds.surface, grounds.soft, grounds.softStrong], dark),
    primaryPressed: shade(colors.primary, -0.08),
    wallpaper: wallpaperOf(tone, dark),
    page: TONES[tone][theme].base,
    ...(moreContrast ? strong : {}),
  }
}

/** The system's own type: it ships optical sizes and tracking, and needs no download. */
export const FONT_FAMILY = [
  '-apple-system',
  'BlinkMacSystemFont',
  "'PingFang SC'",
  "'Segoe UI Variable'",
  "'Segoe UI'",
  "'Microsoft YaHei'",
  "'Noto Sans CJK SC'",
  'system-ui',
  'sans-serif',
].join(', ')

export const MONO_FAMILY = 'ui-monospace, SFMono-Regular, Menlo, Consolas, monospace'

/** The same tokens as CSS custom properties. */
export function cssVariables(p: Palette): Record<string, string> {
  const [risky, fair, good, clean] = QUALITY_SCALE
  return {
    '--tp-primary': p.primary,
    '--tp-primary-hover': p.primaryHover,
    '--tp-on-primary': p.onPrimary,
    '--tp-secondary': p.secondary,
    '--tp-focus': p.focus,
    '--tp-success': p.success,
    '--tp-success-fill': p.successFill,
    '--tp-warning': p.warning,
    '--tp-warning-fill': p.warningFill,
    '--tp-error': p.error,
    '--tp-error-fill': p.errorFill,
    '--tp-info': p.info,
    '--tp-tint-wait': p.tintWait,
    '--tp-tint-good': p.tintGood,
    '--tp-tint-bad': p.tintBad,
    '--tp-tint-info': p.tintInfo,
    '--tp-answer': p.answer,
    '--tp-surface': p.surface,
    '--tp-soft': p.soft,
    '--tp-soft-strong': p.softStrong,
    '--tp-border': p.border,
    '--tp-track': p.track,
    '--tp-text': p.text,
    '--tp-text-muted': p.textMuted,
    '--tp-text-faint': p.textFaint,
    '--tp-knob': p.knob,
    '--tp-badge-text': p.badgeText,
    '--tp-wallpaper': p.wallpaper,
    '--tp-frame': p.frame,
    '--tp-page': p.page,
    '--tp-raised-shadow': p.raisedShadow,
    '--tp-pop-shadow': p.popShadow,
    '--tp-drawer-shadow': p.drawerShadow,
    '--tp-veil': p.veil,
    '--tp-beam': p.beam,
    '--tp-beam-end': p.beamEnd,
    '--tp-sheen': p.sheen,
    '--tp-media': p.media,
    '--tp-on-media': p.onMedia,
    '--tp-quality-scale': `linear-gradient(90deg, ${risky}, ${fair} 45%, ${good} 70%, ${clean})`,
    ...Object.fromEntries(HUES.map((value, i) => [`--tp-hue-${i}`, value])),
  }
}

/** The colour of the n-th pool, account or vendor of a list, as a CSS value. */
export function hue(index: number): string {
  return `var(--tp-hue-${((index % HUES.length) + HUES.length) % HUES.length})`
}
