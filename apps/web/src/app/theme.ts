import type { GlobalThemeOverrides } from 'naive-ui'

/**
 * Design tokens. Coral is the action colour (buttons, links, focus); cyan marks where you are
 * (active navigation, selection). Both palettes share the brand colours and differ in surfaces
 * and text. This is the only place colours are defined: Naive UI gets them as theme overrides,
 * page styles read them as `--tp-*` CSS variables (see `cssVariables`).
 */
export interface Palette {
  primary: string
  primaryHover: string
  primaryPressed: string
  secondary: string
  success: string
  warning: string
  error: string
  info: string
  primarySoft: string
  secondarySoft: string
  successSoft: string
  warningSoft: string
  infoSoft: string
  errorSoft: string
  page: string
  surface: string
  border: string
  text: string
  textMuted: string
  cardShadow: string
  /** Backdrop behind photos and video (phone previews, players), and text over it. */
  media: string
  onMedia: string
}

const brand = {
  primary: '#FB9678',
  primaryHover: '#FCAB93',
  primaryPressed: '#E5856A',
  secondary: '#03C9D7',
  success: '#05B187',
  warning: '#FFAE1F',
  error: '#F94D4D',
  info: '#539BFF',
}

export const lightPalette: Palette = {
  ...brand,
  primarySoft: '#FFF0EB',
  secondarySoft: '#E5FAFB',
  successSoft: '#E6F7F3',
  warningSoft: '#FFF6E5',
  infoSoft: '#EBF3FF',
  errorSoft: '#FFEDED',
  page: '#F6F6F6',
  surface: '#FFFFFF',
  border: '#E5EAEF',
  text: '#11142D',
  textMuted: '#777E89',
  cardShadow: 'rgba(145, 158, 171, 0.3) 0 0 2px 0, rgba(145, 158, 171, 0.12) 0 12px 24px -4px',
  media: '#16181D',
  onMedia: '#FFFFFF',
}

export const darkPalette: Palette = {
  ...brand,
  primarySoft: 'rgba(251, 150, 120, 0.14)',
  secondarySoft: 'rgba(3, 201, 215, 0.14)',
  successSoft: 'rgba(5, 177, 135, 0.14)',
  warningSoft: 'rgba(255, 174, 31, 0.14)',
  infoSoft: 'rgba(83, 155, 255, 0.14)',
  errorSoft: 'rgba(249, 77, 77, 0.14)',
  page: '#171C23',
  surface: '#1F2630',
  border: '#333F55',
  text: '#EAEFF4',
  textMuted: '#7C8FAC',
  cardShadow: 'none',
  media: '#0B0D12',
  onMedia: '#FFFFFF',
}

const FONT_FAMILY = [
  "'DM Sans Variable'",
  "'PingFang SC'",
  "'Hiragino Sans GB'",
  "'Microsoft YaHei'",
  "'Noto Sans CJK SC'",
  "'Noto Sans SC'",
  'system-ui',
  'sans-serif',
].join(', ')

export function themeOverrides(p: Palette): GlobalThemeOverrides {
  return {
    common: {
      fontFamily: FONT_FAMILY,
      fontWeightStrong: '600',
      primaryColor: p.primary,
      primaryColorHover: p.primaryHover,
      primaryColorPressed: p.primaryPressed,
      primaryColorSuppl: p.primaryHover,
      successColor: p.success,
      warningColor: p.warning,
      errorColor: p.error,
      infoColor: p.info,
      bodyColor: p.page,
      cardColor: p.surface,
      modalColor: p.surface,
      popoverColor: p.surface,
      borderColor: p.border,
      dividerColor: p.border,
      textColor1: p.text,
      textColor2: p.text,
      textColor3: p.textMuted,
      borderRadius: '7px',
      borderRadiusSmall: '5px',
      heightMedium: '40px',
      heightLarge: '44px',
    },
    Layout: {
      color: p.page,
      siderColor: p.surface,
      headerColor: p.surface,
      siderBorderColor: p.border,
      headerBorderColor: p.border,
    },
    Menu: {
      itemHeight: '44px',
      borderRadius: '7px',
      fontSize: '15px',
      itemTextColor: p.text,
      itemIconColor: p.text,
      groupTextColor: p.text,
      itemColorHover: p.secondarySoft,
      itemTextColorHover: p.secondary,
      itemIconColorHover: p.secondary,
      itemColorActive: p.secondary,
      itemColorActiveHover: p.secondary,
      itemColorActiveCollapsed: p.secondary,
      itemTextColorActive: '#FFFFFF',
      itemTextColorActiveHover: '#FFFFFF',
      itemIconColorActive: '#FFFFFF',
      itemIconColorActiveHover: '#FFFFFF',
      itemIconColorCollapsed: p.text,
    },
    Card: {
      borderRadius: '7px',
      borderColor: p.cardShadow === 'none' ? p.border : 'transparent',
      paddingMedium: '20px 24px 24px',
      titleFontSizeMedium: '18px',
      titleFontWeight: '600',
    },
    Button: {
      fontWeight: '500',
      textColorPrimary: '#FFFFFF',
      textColorHoverPrimary: '#FFFFFF',
      textColorPressedPrimary: '#FFFFFF',
      textColorFocusPrimary: '#FFFFFF',
      textColorDisabledPrimary: '#FFFFFF',
    },
    Form: { labelFontWeight: '600' },
    Tag: { borderRadius: '5px' },
    Dropdown: { optionHeightMedium: '38px', borderRadius: '7px' },
  }
}

/** The same tokens as CSS custom properties, for page-level styles. */
export function cssVariables(p: Palette): Record<string, string> {
  return {
    '--tp-primary': p.primary,
    '--tp-secondary': p.secondary,
    '--tp-success': p.success,
    '--tp-warning': p.warning,
    '--tp-error': p.error,
    '--tp-info': p.info,
    '--tp-primary-soft': p.primarySoft,
    '--tp-secondary-soft': p.secondarySoft,
    '--tp-success-soft': p.successSoft,
    '--tp-warning-soft': p.warningSoft,
    '--tp-info-soft': p.infoSoft,
    '--tp-error-soft': p.errorSoft,
    '--tp-page': p.page,
    '--tp-surface': p.surface,
    '--tp-border': p.border,
    '--tp-text': p.text,
    '--tp-text-muted': p.textMuted,
    '--tp-card-shadow': p.cardShadow,
    '--tp-media': p.media,
    '--tp-on-media': p.onMedia,
    '--tp-radius': '7px',
  }
}
