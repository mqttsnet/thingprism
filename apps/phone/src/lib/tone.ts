/** Ionic colours for the web app's status tones (STATUS_TONE of each area). */
export type Tone = 'default' | 'info' | 'success' | 'warning' | 'error'

export const TONE_COLOR: Record<Tone, 'medium' | 'tertiary' | 'success' | 'warning' | 'danger'> = {
  default: 'medium',
  info: 'tertiary',
  success: 'success',
  warning: 'warning',
  error: 'danger',
}
