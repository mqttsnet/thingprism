import type { SearchProvider } from '@/app/search'
import { t } from '@/shared/i18n/text'

import { fetchToolkit } from './api'
import { iconOf } from './kinds'

const provider: SearchProvider = {
  order: 60,
  load: async (workspaceId) =>
    (await fetchToolkit(workspaceId)).map((item) => ({
      id: `toolkit-${item.id}`,
      label: item.name,
      kind: t(`toolkit.kind.${item.kind}`),
      icon: iconOf(item),
      words: [item.description],
      to: { name: 'toolkit', params: { workspaceId }, query: { kind: item.kind === 'skill' ? undefined : item.kind, id: item.id } },
    })),
}

export default provider
