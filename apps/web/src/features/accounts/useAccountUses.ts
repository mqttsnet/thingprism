import { useRouter } from 'vue-router'

import { useLaunch } from '@/features/instances/useLaunch'
import { useWorkspaceId } from '@/shared/api/workspace'
import { t } from '@/shared/i18n/text'

import type { Account } from './api'
import { useSignInFlow } from './signInFlow'
import { missingUses, shownLogins } from './uses'
import { useVendors, type Provider, type Use } from './vendors'

/** One thing an account is, or could be, used for, and the button for it. */
export interface AccountUse {
  use: Use
  provider: Provider
  /** Signed in for it; if not, `run` signs in. */
  ready: boolean
  icon: string
  label: string
  run: () => void
}

/** What each account is for; the same in the list, on cards, in the menu and in the details. */
export function useAccountUses() {
  const router = useRouter()
  const workspaceId = useWorkspaceId()
  const signIn = useSignInFlow()
  const { vendorById } = useVendors()
  const { launchAccount } = useLaunch()

  const openChat = (account: Account) =>
    void router.push({ name: 'chat', params: { workspaceId: workspaceId.value }, query: { id: account.id } })

  /** The uses an account is signed in for, or was until its login expired. */
  function usesOf(account: Account): AccountUse[] {
    return shownLogins(account).flatMap((login): AccountUse[] => {
      const { use } = login
      const provider = vendorById.value.get(account.vendor_id)?.[use]
      if (!provider) return []
      if (login.status === 'needs_login') {
        const label = t('accounts.signInAgainTo', { tool: provider.name })
        return [{ use, provider, ready: false, icon: 'key', label, run: () => signIn.open({ kind: 'login', account, use }) }]
      }
      return [
        use === 'work'
          ? { use, provider, ready: true, icon: 'run', label: t('accounts.workWith', { tool: provider.name }), run: () => void launchAccount(account) }
          : { use, provider, ready: true, icon: 'chat', label: t('accounts.chatOn', { site: provider.name }), run: () => openChat(account) },
      ]
    })
  }

  /** What the vendor has and the account is not signed in for: 「也用来对话…」. */
  function moreUsesOf(account: Account): AccountUse[] {
    const vendor = vendorById.value.get(account.vendor_id)
    return missingUses(account, vendor).flatMap((use) => {
      const provider = vendor?.[use]
      if (!provider) return []
      const run = () => signIn.open({ kind: 'login', account, use })
      return [{ use, provider, ready: false, icon: use === 'work' ? 'run' : 'chat', label: t(`accounts.alsoFor.${use}`), run }]
    })
  }

  return { usesOf, moreUsesOf }
}
