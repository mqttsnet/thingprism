import { useRouter } from 'vue-router'

import type { Account } from '@/features/accounts/api'
import { useAccounts } from '@/features/accounts/api'
import { useSignInFlow } from '@/features/accounts/signInFlow'
import { useVendors } from '@/features/accounts/vendors'
import type { Pool } from '@/features/pools/api'
import { useProxies } from '@/features/proxies/api'
import { attempt } from '@/shared/api/attempt'
import { useWorkspaceId } from '@/shared/api/workspace'
import { t } from '@/shared/i18n/text'
import { toastDone, toastInfo } from '@/shared/ui/toast'

import { useInstanceApi, useInstances, type Instance } from './api'
import { bindingOf, sameBinding, useWindowForm, type Binding } from './windowForm'

/**
 * 「启动」 on an account or a pool: open the window that already belongs to it, or ask for what a new
 * one needs. What stands in the way is said before anything starts, with the button that solves it.
 */
export function useLaunch() {
  const router = useRouter()
  const workspaceId = useWorkspaceId()
  const instances = useInstances()
  const accounts = useAccounts()
  const proxies = useProxies()
  const { vendorById, providerName } = useVendors()
  const api = useInstanceApi()
  const signIn = useSignInFlow()
  const form = useWindowForm()

  const go = (name: string, query?: Record<string, string>) =>
    void router.push({ name, params: { workspaceId: workspaceId.value }, query })

  const windowsOf = (binding: Binding) => (instances.data.value ?? []).filter((i) => sameBinding(bindingOf(i), binding))

  async function start(instance: Instance, name: string) {
    const result = await attempt(api.start(instance.id), t('common.failed'))
    if (!result) return
    const params = { account: name, tool: providerName(instance.provider), window: instance.name }
    toastDone(t('launch.started', params), { label: t('launch.show'), run: () => go('instances') })
  }

  async function open(binding: Binding, provider: string, name: string) {
    const stopped = windowsOf(binding).find((i) => i.state === 'stopped' || (i.state === 'failed' && !i.fix))
    if (stopped) await start(stopped, name)
    else form.create(provider, binding)
  }

  /** Whether the account's way out is fit to use; says so when it is not. */
  function proxyReady(account: Account): boolean {
    const proxy = account.proxy_id ? proxies.byId.value.get(account.proxy_id) : undefined
    if (proxy?.state !== 'down' && proxy?.state !== 'changed') return true
    const show = () => go('proxies', { id: proxy.id })
    if (proxy.state === 'changed') toastInfo(t('launch.exitChanged', { proxy: proxy.name }), { label: t('launch.look'), run: show })
    else toastInfo(t('launch.proxyDown', { proxy: proxy.name }), { label: t('launch.changeProxy'), run: show })
    return false
  }

  async function launchAccount(account: Account) {
    const provider = vendorById.value.get(account.vendor_id)?.work
    if (!provider) return
    const login = account.logins.find((l) => l.provider === provider.id)
    if (!login || login.status === 'needs_login') {
      signIn.open({ kind: 'login', account, use: 'work' }, () => void launchAccount(accounts.byId.value.get(account.id) ?? account))
      return
    }
    if (proxyReady(account)) await open({ kind: 'account', id: login.account_id }, provider.id, account.name)
  }

  async function launchPool(pool: Pool) {
    const next = pool.next_account_id ? accounts.byId.value.get(pool.next_account_id) : undefined
    if (!next || !pool.provider) {
      toastInfo(t('launch.poolEmpty'))
      return
    }
    await open({ kind: 'pool', id: pool.id }, pool.provider, next.name)
  }

  return { launchAccount, launchPool }
}
