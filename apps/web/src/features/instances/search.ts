import type { SearchProvider } from '@/app/search'
import { t } from '@/shared/i18n/text'

import { fetchInstances } from './api'

const provider: SearchProvider = {
  order: 30,
  load: async (workspaceId) =>
    (await fetchInstances(workspaceId)).map((window) => ({
      id: `window-${window.id}`,
      label: window.name,
      kind: t('windows.window'),
      icon: 'run',
      words: [window.provider, window.working_dir],
      to: { name: 'instances', params: { workspaceId } },
    })),
}

export default provider
