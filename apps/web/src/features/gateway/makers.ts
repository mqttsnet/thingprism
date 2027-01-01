import { useVendors } from '@/features/accounts/vendors'
import { hasText, t } from '@/shared/i18n/text'

import { OTHER } from './models'

/** Who made a model, as people say it: a vendor may be known here by its chat site, which is called otherwise. */
export function useMakers() {
  const { vendorLabel, vendorIcon } = useVendors()
  const nameOf = (id: string) => {
    if (id === OTHER) return t('gateway.pick.other')
    return hasText(`makerNames.${id}`) ? t(`makerNames.${id}`) : vendorLabel(id)
  }
  return { nameOf, iconOf: (id: string | null | undefined) => (id ? vendorIcon(id) : undefined) }
}
