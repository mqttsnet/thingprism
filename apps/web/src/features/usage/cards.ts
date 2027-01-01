import { metered } from '@/features/accounts/quota'
import { t } from '@/shared/i18n/text'
import { formatTokens } from '@/shared/lib/format'
import { addTo, defineCardExtensions } from '@/shared/ui/card'

import { useTokensToday } from './today'

/** What an account has used today stands on its card. Where that is the main thing, it is there already. */
export default defineCardExtensions({
  account: () => {
    const today = useTokensToday()
    return (card, account) => {
      const used = metered(account) ? 0 : today(account)
      return used ? addTo(card, { facts: [{ icon: 'chart', text: t('usage.card.today', { tokens: formatTokens(used) }) }] }) : card
    }
  },
})
