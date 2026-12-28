import { locale, t } from '../i18n/text'

/** Flags by ISO 3166 country code. Windows draws no flag emoji, so they are pictures. */
const files = import.meta.glob<string>('../../assets/icons/flags/*.svg', { eager: true, query: '?url', import: 'default' })

const URLS = new Map(Object.entries(files).map(([path, url]) => [/([^/]+)\.svg$/.exec(path)![1]!, url]))

/** Address of a country's flag; undefined for the few with drawings too heavy to ship. */
export function flagUrl(country: string | null | undefined): string | undefined {
  return country ? URLS.get(country.toLowerCase()) : undefined
}

/** Short names for regions the browser's own list spells out at length. */
const SHORT_NAMES: Record<string, string> = { HK: 'countries.hk', MO: 'countries.mo', TW: 'countries.tw' }

const lists = new Map<string, Intl.DisplayNames>()

/** "US" → 美国, "United States". The code itself when it is not a country. */
export function countryName(country: string | null | undefined): string {
  if (!country) return t('common.unknown')
  const code = country.toUpperCase()
  if (SHORT_NAMES[code]) return t(SHORT_NAMES[code])
  let names = lists.get(locale.value)
  if (!names) lists.set(locale.value, (names = new Intl.DisplayNames([locale.value], { type: 'region' })))
  try {
    return names.of(code) ?? code
  } catch {
    return code
  }
}
