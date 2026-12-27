import { hasText, t } from '@/shared/i18n/text'

import type { QualitySource } from './api'

/** What a site says about an address, in the reader's language; its own words for one we do not know. */
export function sourceHint(source: Pick<QualitySource, 'id' | 'description'>): string {
  const key = `proxies.sources.${source.id}`
  return hasText(key) ? t(key) : source.description
}
