import type { GlobalThemeOverrides } from 'naive-ui'

/**
 * Design tokens, the only place colours are defined. Coral is the action colour (one filled button a
 * page), cyan marks where you are and what is on, colour in a list means state. Naive UI gets the
 * tokens as theme overrides, everything else reads them as `--tp-*` CSS variables (`cssVariables`).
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
  success: string
  /** Warnings as text, and as a fill (dots, bars). */
  warning: string
  warningFill: string
  error: string
  info: string
  /** The white panel pages are written on, two steps of grey on it, and hairlines. */
  surface: string
  soft: string
  softStrong: string
  border: string
  track: string
  text: string
  textMuted: string
  textFaint: string
  /** Knob of a switch. */
  knob: string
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

/** From risky to clean, left to right on the scale of an address's quality. */
export const QUALITY_SCALE = ['#E2574C', '#F0A63A', '#8CC152', '#1FA97A'] as const

export const lightPalette: Palette = {
  primary: '#FB9678',
  primaryHover: '#FCA58B',
  primaryPressed: '#F08A6B',
  onPrimary: '#11142D',
  secondary: '#03C9D7',
  success: '#12A37C',
  warning: '#B96B00',
  warningFill: '#F0A63A',
  error: '#D64545',
  info: '#3B7DE0',
  surface: '#FFFFFF',
  soft: '#F4F5F7',
  softStrong: '#ECEEF1',
  border: '#E8EAEE',
  track: '#EEF0F3',
  text: '#11142D',
  textMuted: '#6F7685',
  textFaint: '#A3A9B6',
  knob: '#FFFFFF',
  wallpaper:
    'radial-gradient(60% 70% at 12% 8%, #FFE9E1 0, transparent 70%), radial-gradient(55% 60% at 92% 88%, #D5F3F6 0, transparent 70%), #E9ECF1',
  frame: 'rgba(255, 255, 255, 0.58)',
  page: '#E9ECF1',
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

export const darkPalette: Palette = {
  ...lightPalette,
  success: '#3CCBA0',
  warning: '#F2B84B',
  error: '#FF7B72',
  info: '#79A9FF',
  surface: '#171A25',
  soft: '#202432',
  softStrong: '#2A2F40',
  border: '#282C3B',
  track: '#262B3A',
  text: '#EFF1F7',
  textMuted: '#9AA1B4',
  textFaint: '#646C80',
  wallpaper:
    'radial-gradient(60% 70% at 12% 8%, #2A1D22 0, transparent 70%), radial-gradient(55% 60% at 92% 88%, #0E2A31 0, transparent 70%), #0B0D14',
  frame: 'rgba(32, 36, 50, 0.55)',
  page: '#0B0D14',
  raisedShadow: '0 1px 4px rgba(0, 0, 0, 0.35)',
  popShadow: '0 18px 50px -14px #000000, 0 0 0 1px rgba(255, 255, 255, 0.09)',
  drawerShadow: '-24px 0 50px -30px #000000',
  veil: 'rgba(0, 0, 0, 0.45)',
  beam: '#FFFFFF',
  beamEnd: '#FFFFFF',
  sheen: '0.28',
}

/** Text and lines for people who ask the system for more contrast. */
export function withMoreContrast(p: Palette, dark: boolean): Palette {
  return dark
    ? { ...p, textMuted: '#C6CBD8', textFaint: '#9AA1B4', border: '#5A6177' }
    : { ...p, textMuted: '#4A5060', textFaint: '#6B7282', border: '#B9BECA' }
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

/** Naive UI is used for date pickers, long selects and the administration tables. */
export function themeOverrides(p: Palette): GlobalThemeOverrides {
  const field = {
    border: '1px solid transparent',
    borderHover: '1px solid transparent',
    borderFocus: `1px solid ${p.secondary}`,
    boxShadowFocus: 'none',
  }
  return {
    common: {
      fontFamily: FONT_FAMILY,
      fontFamilyMono: MONO_FAMILY,
      fontWeightStrong: '600',
      primaryColor: p.primary,
      primaryColorHover: p.primaryHover,
      primaryColorPressed: p.primaryPressed,
      primaryColorSuppl: p.primaryHover,
      successColor: p.success,
      warningColor: p.warningFill,
      errorColor: p.error,
      infoColor: p.info,
      bodyColor: 'transparent',
      cardColor: p.surface,
      modalColor: p.surface,
      popoverColor: p.surface,
      tableColor: p.surface,
      tableHeaderColor: p.surface,
      tableColorHover: p.soft,
      inputColor: p.soft,
      borderColor: p.border,
      dividerColor: p.border,
      textColor1: p.text,
      textColor2: p.text,
      textColor3: p.textMuted,
      borderRadius: '11px',
      borderRadiusSmall: '7px',
      heightMedium: '38px',
      heightLarge: '42px',
      boxShadow1: p.raisedShadow,
      boxShadow2: p.popShadow,
      boxShadow3: p.popShadow,
    },
    Card: {
      borderRadius: '16px',
      borderColor: p.border,
      paddingMedium: '18px 20px 20px',
      titleFontSizeMedium: '15px',
      titleFontWeight: '600',
    },
    Button: {
      fontWeight: '500',
      textColorPrimary: p.onPrimary,
      textColorHoverPrimary: p.onPrimary,
      textColorPressedPrimary: p.onPrimary,
      textColorFocusPrimary: p.onPrimary,
      textColorDisabledPrimary: p.onPrimary,
    },
    Input: { ...field, colorFocus: p.surface },
    InternalSelection: {
      ...field,
      borderActive: `1px solid ${p.secondary}`,
      boxShadowActive: 'none',
      color: p.soft,
      colorActive: p.soft,
    },
    Switch: { railColorActive: p.secondary, railColor: p.softStrong },
    Checkbox: { colorChecked: p.text, borderChecked: `1px solid ${p.text}`, checkMarkColor: p.surface },
    Form: { labelFontWeight: '500' },
    Tag: { borderRadius: '7px' },
    Dropdown: { optionHeightMedium: '36px', borderRadius: '14px' },
    Dialog: { borderRadius: '20px' },
  }
}

/** The same tokens as CSS custom properties. */
export function cssVariables(p: Palette): Record<string, string> {
  const [risky, fair, good, clean] = QUALITY_SCALE
  return {
    '--tp-primary': p.primary,
    '--tp-primary-hover': p.primaryHover,
    '--tp-on-primary': p.onPrimary,
    '--tp-secondary': p.secondary,
    '--tp-success': p.success,
    '--tp-warning': p.warning,
    '--tp-warning-fill': p.warningFill,
    '--tp-error': p.error,
    '--tp-info': p.info,
    '--tp-surface': p.surface,
    '--tp-soft': p.soft,
    '--tp-soft-strong': p.softStrong,
    '--tp-border': p.border,
    '--tp-track': p.track,
    '--tp-text': p.text,
    '--tp-text-muted': p.textMuted,
    '--tp-text-faint': p.textFaint,
    '--tp-knob': p.knob,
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
