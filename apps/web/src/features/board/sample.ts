import { ACCOUNT_COLORS } from '@/app/accountColors'
import { i18n } from '@/shared/i18n/text'

import { AUTO, BOARD_VERSION, type BoardContent, type BoardGlance, type BoardItem, type BoardLook } from './content'

/**
 * Invented accounts, for a card of which nothing is known yet (the library in the settings) and for trying the
 * board without the desktop app (./window/pretend).
 */
export function sampleContent(language: BoardContent['language'], now: Date): BoardContent {
  const say = (key: string) => i18n.global.t(key, {}, { locale: language })
  const n = (name: string) => say(`board.sample.${name}`)
  const quota = (kind: string) => ({ label: say(`board.quota.${kind}.label`), title: say(`board.quota.${kind}.title`) })
  const later = (minutes: number) => new Date(now.getTime() + minutes * 60_000).toISOString()
  const account = (id: string, name: string, vendor: string, vendor_name: string, slot: number, left: [number, number], minutes: [number, number], use: string | null = null) => ({
    id,
    name,
    vendor,
    vendor_name,
    color: ACCOUNT_COLORS.light[slot]!,
    color_dark: ACCOUNT_COLORS.dark[slot]!,
    use,
    quotas: [
      { ...quota('five_hour'), left: left[0], resets_at: later(minutes[0]) },
      { ...quota('week'), left: left[1], resets_at: later(minutes[1]) },
    ],
    amount: null,
    used_today: null,
    proxy: 'proxy',
    state: 'ok' as const,
    back_at: null,
  })
  return {
    v: BOARD_VERSION,
    language,
    at: now.toISOString(),
    low: 20,
    accounts: [
      account('office', n('office'), 'openai', 'ChatGPT', 1, [81, 64], [134, 4300], n('shop')),
      account('main', n('main'), 'claude', 'Claude', 3, [93, 71], [201, 7300], n('phone')),
      account('own', n('own'), 'openai', 'ChatGPT', 2, [46, 58], [40, 2900]),
      account('design', n('design'), 'claude', 'Claude', 6, [54, 80], [95, 5200]),
      account('kimi', 'Kimi', 'kimi', 'Kimi', 4, [67, 88], [62, 8000]),
    ],
    in_use: ['office', 'main'],
    windows: [
      { id: 'phone', name: n('phone'), vendor: 'claude', account: 'main', state: 'waiting' },
      { id: 'shop', name: n('shop'), vendor: 'openai', account: 'office', state: 'busy' },
      { id: 'site', name: n('site'), vendor: 'openai', account: 'office', state: 'idle' },
    ],
    tokens: { today: 18_400_000, minute: 6100, hours: [2, 1, 1, 0, 0, 0, 1, 3, 5, 9, 12, 10, 8, 11, 16, 14, 22, 24, 17, 0, 0, 0, 0, 0].map((h) => h * 110_000), hour: 18 },
    pools: [{ id: 'pool', name: n('pool'), left: 64, next: 'office', back_at: null, members: [{ id: 'office', left: 81 }, { id: 'own', left: 46 }] }],
    proxies: [{ id: 'proxy', name: n('proxy'), country: 'us', place: n('place'), ms: 128, state: 'ok' }],
    gateway: { today: 1284, hours: [4, 6, 5, 8, 7, 11, 9, 13, 12, 10, 14] },
  }
}

const item = (id: string, kind: BoardItem['kind'], size: BoardItem['size']): BoardItem => ({ id, kind, size, of: AUTO, draw: 'ring' })

export const SAMPLE_LOOK: BoardLook = {
  on: true,
  shape: 'board',
  columns: 2,
  size: 100,
  clear: 55,
  colour: 'auto',
  top: true,
  hide_in_full_screen: true,
  click_through: false,
  still: false,
  items: [item('a', 'quota', 'm'), item('b', 'tokens', 's'), item('c', 'work', 's'), item('d', 'many', 'm')],
}

export const SAMPLE_GLANCE: BoardGlance = { hover: true, beside: 'percent', percent: 81, low: false, tooltip: 'ThingPrism' }
