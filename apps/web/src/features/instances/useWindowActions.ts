import { useRouter } from 'vue-router'

import { usePreferences } from '@/app/preferences'
import { useAccounts } from '@/features/accounts/api'
import { useSignInFlow } from '@/features/accounts/signInFlow'
import { useVendors, type Provider } from '@/features/accounts/vendors'
import { useDeviceApi, useDevices } from '@/features/devices/api'
import { useConnectFlow } from '@/features/devices/connectFlow'
import { useComputers } from '@/features/devices/useComputers'
import { attempt } from '@/shared/api/attempt'
import { useWorkspaceId } from '@/shared/api/workspace'
import { t } from '@/shared/i18n/text'
import { inDesktopApp, pickFolder } from '@/shared/native/desktop'
import { askText, choose } from '@/shared/ui/dialogs'
import { toastDone, toastUndo } from '@/shared/ui/toast'

import { useInstanceApi, type Conversation, type Instance } from './api'
import type { Fix } from './state'
import { isUpdating, stepFor } from './toolUpdate'
import { createBody, fieldsFor, openModes, usualTerminal } from './windowFields'
import { bindingOf, useWindowForm } from './windowForm'

/** What can be done with a window; what went wrong comes with the one step that solves it. */
export function useWindowActions() {
  const api = useInstanceApi()
  const devices = useDeviceApi()
  const computers = useDevices()
  const usable = useComputers('run')
  const preferences = usePreferences()
  const connect = useConnectFlow()
  const accounts = useAccounts()
  const router = useRouter()
  const workspaceId = useWorkspaceId()
  const signIn = useSignInFlow()
  const form = useWindowForm()
  const { providerName } = useVendors()

  const params = (window: Pick<Instance, 'name'>) => ({ name: window.name })

  async function start(window: Instance) {
    if (await attempt(api.start(window.id), t('common.failed'))) toastDone(t('windows.starting', params(window)))
  }

  async function stop(window: Instance) {
    if (await attempt(api.stop(window.id), t('common.failed'))) toastDone(t('windows.stopped', params(window)))
  }

  async function stopAll() {
    if (await attempt(api.stopAll(), t('common.failed'))) toastDone(t('windows.allStopped'))
  }

  const focus = (window: Instance) => attempt(api.focus(window.id), t('common.failed'))

  async function duplicate(window: Instance) {
    const copy = await attempt(api.duplicate(window.id), t('common.failed'))
    if (copy) toastDone(t('windows.duplicated', params(copy.value)))
  }

  /** Off the list at once. The project's folder is never touched. */
  function remove(window: Instance) {
    const restore = api.hide(window.id)
    toastUndo(t('windows.removed', params(window)), {
      commit: () => void attempt(api.remove(window.id), t('common.failed')),
      undo: restore,
    })
  }

  /** Where the files of a temporary window shall stay. The system's dialog where there is one. */
  async function keep(window: Instance) {
    const here = !!window.device_id && computers.byId.value.get(window.device_id)?.is_this
    const picked = here && inDesktopApp() ? await pickFolder(t('windows.temporary.keepTitle')).catch(() => null) : ''
    if (picked === null) return
    const path = await askText({
      title: t('windows.temporary.keepTitle'),
      description: t('windows.temporary.keepHint'),
      value: picked ? `${picked}/${window.name}` : '',
      placeholder: t('windows.folderExample'),
    })
    const kept = path && (await attempt(api.keep(window.id, path), t('common.failed')))
    if (kept) toastDone(t('windows.temporary.kept', { folder: kept.value.working_dir }))
  }

  /** A window without a folder, with one account: to try something quickly. */
  async function openTemporary(provider: Provider, accountId: string) {
    if (usable.lacks.value === 'computer') return connect.start()
    const computer = usable.ready.value[0]
    const mode = openModes(provider, computer)[0]?.mode ?? 'cli'
    const body = createBody(
      { ...fieldsFor({ kind: 'new', provider: provider.id, binding: { kind: 'account', id: accountId } }), openMode: mode, temporary: true, terminal: usualTerminal(computer, preferences.terminal) },
      t('windows.temporary.name'),
    )
    const made = await attempt(api.create(body), t('common.failed'))
    if (made) toastDone(t('windows.starting', params(made.value)))
  }

  async function resume(conversation: Conversation) {
    if (await attempt(api.resume(conversation.id), t('common.failed'))) toastDone(t('windows.resumed', { title: conversation.title }))
  }

  /** The tool was not found: pick a place where it might be, or type one. Answers whether one is set. */
  async function choosePath(window: Pick<Instance, 'device_id' | 'provider' | 'open_mode'>): Promise<boolean> {
    const { device_id: device, provider, open_mode: mode } = window
    if (!device) return false
    const found = await attempt(devices.toolCandidates(device, provider, mode), t('common.failed'))
    if (!found) return false
    const OTHER = ''
    const picked = await choose({
      title: t('windows.toolWhere', { tool: providerName(provider) }),
      description: t('windows.toolNotFound'),
      options: [...found.value.map((path) => ({ value: path, label: path, icon: 'file' })), { value: OTHER, label: t('windows.toolOther'), icon: 'edit' }],
    })
    if (picked === null) return false
    const path = picked || (await askText({ title: t('windows.toolPath'), placeholder: t('windows.toolPathExample') }))
    if (!path || !(await attempt(devices.setToolPath(device, provider, mode, path), t('common.failed')))) return false
    toastDone(t('windows.toolSet'))
    return true
  }

  function signInAgain(window: Instance) {
    const id = window.active_account_id ?? window.account_id
    const account = id ? accounts.byId.value.get(id) : undefined
    if (account) signIn.open({ kind: 'login', account, use: 'work' }, () => void start(window))
    else form.switching = window.id
  }

  /** It takes minutes. The button turns while it goes on, and starts the window when it is done. */
  async function updateTool(window: Instance) {
    if (!window.device_id) return
    if (await attempt(devices.upgradeTool(window.device_id, window.provider), t('common.failed'))) {
      toastDone(t('windows.toolUpdating', { tool: providerName(window.provider) }))
    }
  }

  async function newConversation(window: Instance) {
    const binding = bindingOf(window)
    const body = { account_id: binding?.kind === 'account' ? binding.id : null, pool_id: binding?.kind === 'pool' ? binding.id : null }
    if (await attempt(api.switchTo(window.id, { ...body, keep_conversation: false }), t('common.failed'))) await start(window)
  }

  const FIXES: Record<Fix, (window: Instance) => unknown> = {
    tool_path: choosePath,
    sign_in: signInAgain,
    proxy: (window) => {
      const id = window.proxy_id ?? accounts.byId.value.get(window.active_account_id ?? window.account_id ?? '')?.proxy_id
      void router.push({ name: 'proxies', params: { workspaceId: workspaceId.value }, query: id ? { id } : {} })
    },
    working_dir: form.edit,
    space_busy: start,
    close_original: start,
    new_conversation: newConversation,
    tool_update: updateTool,
    retry: start,
  }
  const computerOf = (window: Instance) => (window.device_id ? computers.byId.value.get(window.device_id) : undefined)
  const step = (window: Instance) => stepFor(window, computerOf(window))
  const updating = (window: Instance) => isUpdating(window, computerOf(window))
  const fix = (window: Instance) => FIXES[step(window)](window)

  return { keep, openTemporary, start, stop, stopAll, focus, duplicate, remove, resume, fix, step, updating, computerOf, locate: choosePath }
}
