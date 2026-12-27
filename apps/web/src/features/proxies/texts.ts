import { countryName } from '@/shared/icons/flags'
import { cityName } from '@/shared/lib/region'

import type { Proxy, ProxyExit } from './api'

/** Checks answer with English city names; the ones that name a time zone are known in every language. */
function cityText({ city, timezone }: Pick<ProxyExit, 'city' | 'timezone'>): string {
  if (!city) return ''
  const zoneCity = timezone?.split('/').at(-1)?.replaceAll('_', ' ')
  return timezone && zoneCity === city ? cityName(timezone) : city
}

/** 「美国 · 洛杉矶」; a city that is the country (新加坡) is said once. */
export function placeText(exit: Pick<ProxyExit, 'country' | 'city' | 'timezone'> | null | undefined): string {
  if (!exit) return ''
  const country = exit.country ? countryName(exit.country) : ''
  return [...new Set([country, cityText(exit)])].filter(Boolean).join(' · ')
}

/**
 * 「SOCKS5 · us1.proxy.example:1080」; never the user name or the password. Members see only the kind of
 * a proxy that was given to them, not where it is.
 */
export function addressText({ kind, host, port }: Pick<Proxy, 'kind'> & { host: string | null; port: number | null }): string {
  return host === null ? kind.toUpperCase() : `${kind.toUpperCase()} · ${host}:${port}`
}
