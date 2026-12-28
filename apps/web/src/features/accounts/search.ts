import type { SearchProvider } from '@/app/search'
import { t } from '@/shared/i18n/text'

import { fetchAccounts } from './api'

/** Accounts by name, e-mail, tag and vendor. */
const provider: SearchProvider = {
  order: 10,
  load: async (workspaceId) =>
    (await fetchAccounts(workspaceId)).map((account) => ({
      id: `account-${account.id}`,
      label: account.name,
      kind: t('nav.accounts'),
      icon: 'users',
      words: [account.email ?? '', account.vendor_id, ...account.tags, ...account.logins.map((l) => l.provider)],
      to: { name: 'accounts', params: { workspaceId }, query: { id: account.id } },
    })),
}

export default provider
