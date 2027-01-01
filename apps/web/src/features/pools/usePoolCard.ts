import { useAccounts } from '@/features/accounts/api'
import { useAccountColors } from '@/features/accounts/colors'
import { useVendors } from '@/features/accounts/vendors'
import { t } from '@/shared/i18n/text'
import type { CardModel } from '@/shared/ui/card'

import type { Pool } from './api'
import { meteredPool } from './members'

declare module '@/shared/ui/card/types' {
  interface CardKinds {
    pool: Pool
  }
}

/** What a pool's card shows: each member as full as it is, and who answers next. */
export function usePoolCard(pinned: () => ReadonlySet<string>) {
  const accounts = useAccounts()
  const { providerIcon, vendorIcon } = useVendors()
  const hex = useAccountColors()

  return (pool: Pool): CardModel => {
    const members = [...pool.members].sort((a, b) => a.position - b.position).map((m) => ({ ...m, account: accounts.byId.value.get(m.account_id) }))
    const skipped = members.filter((m) => m.state === 'skipped').length
    const next = pool.next_account_id ? accounts.byId.value.get(pool.next_account_id)?.name : undefined
    /** Only API keys: together they have no quota either. */
    const byUse = meteredPool(pool, accounts.byId.value)
    const left = byUse ? null : (pool.remaining ?? null)
    return {
      id: pool.id,
      icon: providerIcon(pool.provider) ?? 'key',
      tint: pool.provider ? undefined : '#03BFD0',
      title: pool.name,
      sub: `${t(`pools.use.${pool.use}`)} · ${t('accounts.accountsCount', { count: members.length })}`,
      pin: undefined,
      badges: [...(pinned().has(pool.id) ? [{ text: t('pools.card.pinned') }] : []), ...(byUse && members.length ? [{ text: t('quota.metered'), title: t('quota.meteredHint') }] : [])],
      ring: left === null ? null : { left, label: t('pools.card.left', { percent: left }) },
      blocks: [
        !byUse && members.some((m) => m.remaining !== null)
          ? {
              type: 'shares',
              label: t('pools.left', { name: pool.name }),
              total: left === null ? undefined : { label: t('pools.together'), left },
              items: members.map((m) => ({ key: m.account_id, label: `${m.account?.name ?? '…'} ${m.remaining === null ? t('common.unknown') : `${m.remaining}%`}`, size: m.remaining ?? 0, color: hex(m.account?.color) })),
            }
          : !byUse && members.length > 0 && { type: 'words', text: t('quota.unknown') },
        members.length ? { type: 'logos', shown: 4, items: members.map((m) => ({ key: m.account_id, icon: (m.account && vendorIcon(m.account.vendor_id)) ?? 'users', label: m.account?.name ?? '…' })), text: skipped ? t('pools.cardSkipped', { count: skipped }) : undefined } : null,
      ],
      state: next ? { tone: skipped ? 'warn' : 'ok', text: t('pools.card.next', { name: next }) } : { tone: 'off', text: t(members.length ? 'pools.card.nobody' : 'pools.card.empty') },
      tone: members.length ? (next ? undefined : 'bad') : 'off',
    }
  }
}
