import { hasText, locale, t } from '../i18n/text'

/** Time zones and languages as people name them: 「洛杉矶 UTC−8」, 「英语（美国）」. */

/** Offered in lists; any other zone is still shown when an account has it. */
export const TIME_ZONES = [
  'America/Los_Angeles',
  'America/Denver',
  'America/Chicago',
  'America/New_York',
  'America/Toronto',
  'America/Sao_Paulo',
  'Europe/London',
  'Europe/Paris',
  'Europe/Berlin',
  'Europe/Amsterdam',
  'Europe/Madrid',
  'Europe/Istanbul',
  'Europe/Moscow',
  'Asia/Dubai',
  'Asia/Kolkata',
  'Asia/Bangkok',
  'Asia/Jakarta',
  'Asia/Ho_Chi_Minh',
  'Asia/Singapore',
  'Asia/Kuala_Lumpur',
  'Asia/Manila',
  'Asia/Hong_Kong',
  'Asia/Taipei',
  'Asia/Shanghai',
  'Asia/Tokyo',
  'Asia/Seoul',
  'Australia/Sydney',
  'Pacific/Auckland',
] as const

export const LANGUAGES = [
  'zh-CN',
  'zh-TW',
  'zh-HK',
  'en-US',
  'en-GB',
  'en-SG',
  'en-AU',
  'en-CA',
  'ja-JP',
  'ko-KR',
  'de-DE',
  'fr-FR',
  'es-ES',
  'es-MX',
  'pt-BR',
  'nl-NL',
  'it-IT',
  'ru-RU',
  'tr-TR',
  'vi-VN',
  'th-TH',
  'id-ID',
] as const

/** Minutes ahead of UTC at a moment (summer time counts); null for a zone the browser does not know. */
export function zoneOffset(zone: string, at: Date): number | null {
  try {
    const parts = new Intl.DateTimeFormat('en-US', {
      timeZone: zone,
      hourCycle: 'h23',
      year: 'numeric',
      month: 'numeric',
      day: 'numeric',
      hour: 'numeric',
      minute: 'numeric',
    }).formatToParts(at)
    const get = (type: string) => Number(parts.find((p) => p.type === type)?.value)
    const local = Date.UTC(get('year'), get('month') - 1, get('day'), get('hour'), get('minute'))
    return Math.round((local - Math.floor(at.getTime() / 60_000) * 60_000) / 60_000)
  } catch {
    return null
  }
}

/** 「UTC−8」, 「UTC+5:30」. */
export function offsetText(minutes: number): string {
  const size = Math.abs(minutes)
  const rest = size % 60 ? `:${String(size % 60).padStart(2, '0')}` : ''
  return `UTC${minutes < 0 ? '−' : '+'}${Math.floor(size / 60)}${rest}`
}

export function cityName(zone: string): string {
  const key = `cities.${zone.replace(/[/-]/g, '_')}`
  return hasText(key) ? t(key) : (zone.split('/').at(-1) ?? zone).replaceAll('_', ' ')
}

export function zoneText(zone: string, at: Date): string {
  const offset = zoneOffset(zone, at)
  if (offset === null) return zone
  // UTC is no city: its name would only be said twice.
  return ['UTC', 'Etc/UTC', 'GMT'].includes(zone) ? offsetText(offset) : `${cityName(zone)} ${offsetText(offset)}`
}

/** The clock on the wall there, with 昨天 or 明天 when it is another day than here. */
export function zoneClock(zone: string, at: Date): string {
  try {
    return new Intl.DateTimeFormat(locale.value, { timeZone: zone, weekday: 'short', hour: '2-digit', minute: '2-digit', hour12: false }).format(at)
  } catch {
    return ''
  }
}

export function languageText(tag: string): string {
  try {
    return new Intl.DisplayNames([locale.value], { type: 'language', languageDisplay: 'standard' }).of(tag) ?? tag
  } catch {
    return tag
  }
}

/** Zone and language of this computer. */
export const computerZone = () => Intl.DateTimeFormat().resolvedOptions().timeZone
export const computerLanguage = () => globalThis.navigator?.language ?? 'en-US'
