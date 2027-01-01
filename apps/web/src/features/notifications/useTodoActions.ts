import { useQueryClient } from '@tanstack/vue-query'
import { useRouter } from 'vue-router'

import { fetchAccounts } from '@/features/accounts/api'
import { useSignInFlow } from '@/features/accounts/signInFlow'
import { fetchInstances, useInstanceApi, type Instance } from '@/features/instances/api'
import { isOpen } from '@/features/instances/state'
import { useWindowActions } from '@/features/instances/useWindowActions'
import { usePoolApi } from '@/features/pools/api'
import { useTerminal } from '@/features/terminal/useTerminal'
import { useTransferFlow } from '@/features/transfer/transferFlow'
import { attempt, reportError } from '@/shared/api/attempt'
import { api, ApiError, unwrap, type Schemas } from '@/shared/api/client'
import { inWorkspace, useWorkspaceId } from '@/shared/api/workspace'
import { t } from '@/shared/i18n/text'
import { openExternal } from '@/shared/lib/openExternal'
import { inDesktopApp, showWindow } from '@/shared/native/desktop'
import { inFront } from '@/shared/native/presence'
import { toastDone, toastInfo, toastUndo } from '@/shared/ui/toast'

import { openLink } from './api'
import type { CardDo } from './faces'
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

/** What a notification says about where it leads. */
export interface Lead {
  link: string
  /** The thing it is about. */
  about?: string | null
}

/** These are answered where they are: nobody has to see the window for them. */
const QUIET: ReadonlySet<CardDo> = new Set(['accept_switch', 'decline_switch'])
export const isQuiet = (what: CardDo) => QUIET.has(what)

/** Being done right now, so that a second press does nothing. */
const going = new Set<string>()
async function once(key: string, work: () => Promise<void>): Promise<void> {
  if (going.has(key)) return
  going.add(key)
  try {
    await work()
  } finally {
    going.delete(key)
  }
}

/**
 * The app may be in the menu bar only, and the button one of the system's notification. Its window comes up when
 * there is something to do or to read in it, and never for an answer that is given already.
 */
async function comeUp(): Promise<void> {
  if (inDesktopApp() && !inFront()) await showWindow().catch(() => undefined)
}

/** What the buttons of to-dos and notifications do: the same in the bell, on a card and in the system's own. */
export function useTodoActions() {
  const router = useRouter()
  const workspaceId = useWorkspaceId()
  const client = useQueryClient()
  const signIn = useSignInFlow()
  const windows = useInstanceApi()
  const windowActions = useWindowActions()
  const pools = usePoolApi()
  const transfer = useTransferFlow()
  const terminal = useTerminal()

  const look = (item: Todo) => {
    void comeUp()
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
    await comeUp()
    if (account && login) signIn.open({ kind: 'login', account, use: login.use }, again)
    else look(item)
  }

  /** `null`: it could not be asked for, which was said. */
  async function windowOf(id: string): Promise<Instance | null | undefined> {
    const found = await attempt(client.fetchQuery({ queryKey: ['instances', workspaceId.value], queryFn: () => fetchInstances(workspaceId.value) }), t('common.failed'))
    return found ? found.value.find((w) => w.id === id) : null
  }

  /** Its own window is on the screen in front of the person. */
  function isHere(window: Instance): boolean {
    const computers = client.getQueryData<Schemas['DeviceOut'][]>(['devices', workspaceId.value])
    return inDesktopApp() && isOpen(window) && !!computers?.some((one) => one.is_this && one.id === window.device_id)
  }

  /** Where it can be seen in the page it is answered there, wherever it runs; else its own window comes up. */
  async function approve(id: string) {
    const window = await windowOf(id)
    if (window?.screen) show(window)
    else if (window !== null) await bringUp(id)
  }

  function show(window: Instance) {
    void comeUp()
    terminal.open(window)
  }

  /** The window of the official tool: ours stays where it is, unless there is something to say. */
  async function bringUp(id: string) {
    if (!(await attempt(windows.focus(id), t('common.failed')))) await comeUp()
  }

  /** Two people, or one person at two computers, may answer the same question: the first one counts. */
  async function answer(poolId: string, yes: boolean) {
    try {
      await pools.answerSuggestion(poolId, yes)
      toastDone(t(yes ? 'notifications.todo.switching' : 'notifications.todo.staying'))
    } catch (error) {
      if (error instanceof ApiError && error.code === 'pool_suggestion_gone') toastInfo(t('notifications.todo.settled'))
      else {
        await comeUp()
        reportError(error, t('common.failed'))
      }
    } finally {
      again()
    }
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

  /** `what`: the button that was pressed; without it, the one that settles the matter or leads to it. */
  function run(item: Todo, what: CardDo = item.action): Promise<void> {
    return once(item.id, async () => {
      const { instance_id: windowId, pool_id: poolId, move_id: moveId, removal_id: removalId } = item.refs
      if (what === 'finish_move' && moveId) {
        await comeUp()
        transfer.openMove(moveId)
      } else if (what === 'open_page' && item.url) openExternal(item.url)
      else if (what === 'done' && removalId) {
        await comeUp() // it can be taken back there
        tickOff(item, removalId)
      }
      // On another computer it cannot be brought to the front from here.
      else if (what === 'approve' && windowId && item.action === 'approve') await approve(windowId)
      else if (isQuiet(what) && poolId) await answer(poolId, what === 'accept_switch')
      else if (what === 'relogin' || what === 'replace_key') await relogin(item)
      else look(item)
    })
  }

  /** The button of a notification that has no to-do (any more). */
  function follow({ link, about }: Lead, what?: CardDo): Promise<void> {
    return once(about ?? link, async () => {
      if (what && isQuiet(what)) return void toastInfo(t('notifications.todo.settled'))
      const window = about && (what === 'see_result' || what === 'keep_files') ? await windowOf(about) : undefined
      if (window && what === 'keep_files' && window.temporary) {
        await comeUp()
        await windowActions.keep(window)
      } else if (window?.screen) show(window)
      else if (window && what === 'see_result' && isHere(window)) await bringUp(window.id)
      else {
        void comeUp()
        openLink(router, link, workspaceId.value)
      }
    })
  }

  return { run, look, follow }
}
