import { useRouter } from 'vue-router'

import { useAccounts } from '@/features/accounts/api'
import { useSignInFlow } from '@/features/accounts/signInFlow'
import { useInstances } from '@/features/instances/api'
import { useWindowActions } from '@/features/instances/useWindowActions'
import { useWindowForm } from '@/features/instances/windowForm'
import { attempt } from '@/shared/api/attempt'
import { useWorkspaceId } from '@/shared/api/workspace'
import { t } from '@/shared/i18n/text'
import { saveFile } from '@/shared/lib/download'
import { toastDone } from '@/shared/ui/toast'

import { useLogApi, type LogEvent } from './api'

export interface Fix {
  label: string
  run: () => void
}

/** The button for what an event says would help. An action this version does not know has none. */
export function useLogActions() {
  const router = useRouter()
  const workspaceId = useWorkspaceId()
  const accounts = useAccounts()
  const windows = useInstances()
  const signIn = useSignInFlow()
  const form = useWindowForm()
  const windowActions = useWindowActions()
  const api = useLogApi()

  const go = (name: string, id?: string) => {
    if (router.hasRoute(name)) void router.push({ name, params: { workspaceId: workspaceId.value }, query: id ? { id } : {} })
  }

  async function exportLogs() {
    const file = await attempt(api.exportFile(), t('common.failed'))
    if (!file) return
    saveFile('thingprism-logs.zip', file.value)
    toastDone(t('logs.exported'))
  }

  function fixOf(event: LogEvent): Fix | undefined {
    const { account_id: accountId, instance_id: windowId, proxy_id: proxyId, pool_id: poolId } = event.refs
    const account = accountId ? accounts.byId.value.get(accountId) : undefined
    const window = windowId ? windows.data.value?.find((w) => w.id === windowId) : undefined
    const fix = (key: string, run: () => void): Fix => ({ label: t(`logs.fix.${key}`), run })
    switch (event.action) {
      case 'relogin': {
        const use = account?.logins.find((l) => l.account_id === accountId)?.use
        return account && use ? fix('relogin', () => signIn.open({ kind: 'login', account, use })) : undefined
      }
      case 'change_proxy':
        return fix('change_proxy', () => (proxyId ? go('proxies', proxyId) : go('accounts', account?.id)))
      case 'locate_tool':
        return window ? fix('locate_tool', () => void windowActions.locate(window)) : undefined
      case 'edit_window':
        return window ? fix('edit_window', () => form.edit(window)) : undefined
      case 'switch_account':
        return window ? fix('switch_account', () => (form.switching = window.id)) : undefined
      case 'open_pool':
        return fix('open_pool', () => go('pools', poolId))
      case 'open_gateway':
        return fix('open_gateway', () => go('gateway'))
      case 'open_settings':
        return fix('open_settings', () => go('settings'))
      case 'add_account':
        return fix('add_account', () => signIn.open({ kind: 'add' }))
      case 'export_logs':
        return fix('export_logs', () => void exportLogs())
      default:
        return undefined
    }
  }

  return { fixOf, exportLogs }
}
