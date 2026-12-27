import type { SearchProvider } from '@/app/search'
import { t } from '@/shared/i18n/text'

import { fetchDevices } from './api'
import { deviceIcon } from './routesText'

const provider: SearchProvider = {
  order: 50,
  load: async (workspaceId) =>
    (await fetchDevices(workspaceId)).map((device) => ({
      id: `device-${device.id}`,
      label: device.name,
      kind: t('nav.devices'),
      icon: deviceIcon(device),
      words: [device.os],
      to: { name: 'settings-devices', params: { workspaceId }, query: { id: device.id } },
    })),
}

export default provider
