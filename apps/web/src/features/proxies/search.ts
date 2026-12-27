import type { SearchProvider } from '@/app/search'
import { t } from '@/shared/i18n/text'

import { fetchProxies } from './api'
import { exitOf } from './state'
import { placeText } from './texts'

const provider: SearchProvider = {
  order: 40,
  load: async (workspaceId) =>
    (await fetchProxies(workspaceId)).map((proxy) => ({
      id: `proxy-${proxy.id}`,
      label: proxy.name,
      kind: t('nav.proxies'),
      country: exitOf(proxy)?.country ?? undefined,
      icon: 'globe',
      words: [proxy.host ?? '', exitOf(proxy)?.ip ?? '', placeText(exitOf(proxy))],
      to: { name: 'proxies', params: { workspaceId }, query: { id: proxy.id } },
    })),
}

export default provider
