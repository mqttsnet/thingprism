import type { SearchProvider } from '@/app/search'
import { t } from '@/shared/i18n/text'

import { fetchPools } from './api'

const provider: SearchProvider = {
  order: 20,
  load: async (workspaceId) =>
    (await fetchPools(workspaceId)).map((pool) => ({
      id: `pool-${pool.id}`,
      label: pool.name,
      kind: t('nav.pools'),
      icon: 'pool',
      words: [pool.provider ?? ''],
      to: { name: 'pools', params: { workspaceId }, query: { id: pool.id } },
    })),
}

export default provider
