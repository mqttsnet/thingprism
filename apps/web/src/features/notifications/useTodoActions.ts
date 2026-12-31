import { useQueryClient } from '@tanstack/vue-query'
import { useRouter } from 'vue-router'

import { fetchAccounts } from '@/features/accounts/api'
import { useSignInFlow } from '@/features/accounts/signInFlow'
import { fetchInstances, useInstanceApi } from '@/features/instances/api'
import { usePoolApi } from '@/features/pools/api'
import { useTerminal } from '@/features/terminal/useTerminal'
import { useTransferFlow } from '@/features/transfer/transferFlow'
import { attempt } from '@/shared/api/attempt'
import { api, unwrap } from '@/shared/api/client'
import { inWorkspace, useWorkspaceId } from '@/shared/api/workspace'
import { t } from '@/shared/i18n/text'
import { toastDone, toastUndo } from '@/shared/ui/toast'

import { tickedOff, type Todo } from './todo'

/** The page an entry belongs to, opened at the thing it is about. */
export function placeOf(item: Todo): { name: string; id?: string } {
  const { instance_id: windowId, proxy_id: proxyId, pool_id: poolId, account_id: accountId } = item.refs
  switch (item.kind) {
    case 'waiting':
      return { name: 'instances', id: windowId ?? undefined }
    case 'switch':
      return { name: 'pools', id: poolId ?? undefined }
    case 'sync':
      return { name: 'settings-sync' }
    default:
      return proxyId ? { name: 'proxies', id: proxyId } : { name: 'accounts', id: accountId ?? undefined }
  }
}

/** What the one button of an entry does. */
export function useTodoActions() {
  const router = useRouter()
  const workspaceId = useWorkspaceId()
  const client = useQueryClient()
  const signIn = useSignInFlow()
  const windows = useInstanceApi()
  const pools = usePoolApi()
  const transfer = useTransferFlow()
  const terminal = useTerminal()

  const look = (item: Todo) => {
    const { name, id } = placeOf(item)
    if (router.hasRoute(name)) void router.push({ name, params: { workspaceId: workspaceId.value }, query: id ? { id } : {} })
  }
  const again = () => void client.invalidateQueries({ queryKey: ['todo'] })

  /** The sheet needs the whole account; the panel may be the first to ask for it. */
  async function relogin(item: Todo) {
    const id = item.refs.account_id
    const found = await attempt(client.ensureQueryData({ queryKey: ['accounts', workspaceId.value], queryFn: () => fetchAccounts(workspaceId.value) }), t('common.failed'))
    const account = found?.value.find((a) => a.logins.some((l) => l.account_id === id))
    const login = account?.logins.find((l) => l.account_id === id)
    if (account && login) signIn.open({ kind: 'login', account, use: login.use }, again)
    else look(item)
  }

  /** Where it can be seen in the page it is answered there, wherever it runs; else its own window comes up. */
  async function approve(id: string) {
    const found = await attempt(client.fetchQuery({ queryKey: ['instances', workspaceId.value], queryFn: () => fetchInstances(workspaceId.value) }), t('common.failed'))
    const window = found?.value.find((w) => w.id === id)
    if (window?.screen) terminal.open(window)
    else if (found) await attempt(windows.focus(id), t('common.failed'))
  }

  /** Off the list at once, and said to the server only when it can no longer be taken back. */
  function tickOff(item: Todo, removalId: string) {
    const params = inWorkspace(workspaceId.value, { id: removalId })
    const back = () => (tickedOff.value = tickedOff.value.filter((id) => id !== item.id))
    tickedOff.value = [...tickedOff.value, item.id]
    toastUndo(t('notifications.todo.tickedOff'), {
      commit: async () => {
        await attempt(unwrap(api.POST('/api/workspaces/{workspace_id}/team/seats/removed/{id}', { params })), t('common.failed'))
        await client.invalidateQueries({ queryKey: ['todo'] })
        back()
      },
      undo: back,
    })
  }

  async function run(item: Todo): Promise<void> {
    const { instance_id: windowId, pool_id: poolId, move_id: moveId, removal_id: removalId } = item.refs
    if (item.action === 'finish_move' && moveId) {
      transfer.openMove(moveId)
    } else if (item.action === 'done' && removalId) {
      tickOff(item, removalId)
    } else if (item.action === 'approve' && windowId) {
      await approve(windowId)
    } else if (item.action === 'accept_switch' && poolId) {
      if (await attempt(pools.answerSuggestion(poolId, true), t('common.failed'))) toastDone(t('notifications.todo.switching'))
      again()
    } else if (item.action === 'relogin') {
      await relogin(item)
    } else {
      look(item)
    }
  }

  return { run, look }
}
