import { useAccounts } from '@/features/accounts/api'
import { attempt } from '@/shared/api/attempt'
import { t } from '@/shared/i18n/text'
import { askText, choose, confirm } from '@/shared/ui/dialogs'
import { toastDone, toastUndo } from '@/shared/ui/toast'

import { useDeviceApi, type Device, type DeviceAllow } from './api'

/** What can be done with a computer. */
export function useDeviceActions() {
  const api = useDeviceApi()
  const accounts = useAccounts()

  /** Looks for installed tools again; the list shows them when the computer has answered. */
  async function scan(device: Device) {
    if (await attempt(api.scan(device.id), t('common.failed'))) toastDone(t('devices.scanning', { name: device.name }))
  }

  async function rename(device: Device) {
    const unnamed = t('devices.thisServer')
    const value = device.name === unnamed ? '' : device.name
    const name = await askText({ title: t('common.rename'), value, placeholder: unnamed })
    if (name) await attempt(api.update(device.id, { name }), t('common.failed'))
  }

  const allow = (device: Device, right: keyof DeviceAllow, on: boolean) =>
    attempt(api.update(device.id, { allow: { ...device.allow, [right]: on } }), t('common.failed'))

  /** Whoever may start a tool on a computer can do there what its owner can, so that is said before. */
  async function share(device: Device, on: boolean) {
    const question = { title: t('devices.shareTitle', { name: device.name }), description: t('devices.sharedMeans'), action: t('devices.shareYes') }
    if (!on || (await confirm(question))) await attempt(api.update(device.id, { access: on ? 'workspace' : 'owner' }), t('common.failed'))
  }

  const keepAwake = (device: Device, on: boolean) => attempt(api.update(device.id, { keep_awake: on }), t('common.failed'))

  /** Answers whether it is disconnected. With accounts on it, what becomes of their sign-ins is asked first. */
  async function disconnect(device: Device): Promise<boolean> {
    const none = accounts.data.value?.every((account) => account.device_id !== device.id) ?? false
    const way = none ? 'keep' : await howToDisconnect(device)
    if (way === 'keep') letGo(device)
    if (way !== 'signOut') return way === 'keep'
    const done = await attempt(api.remove(device.id, true), t('common.failed'))
    if (done) toastDone(t('devices.leave.signedOut', { name: device.name }))
    return !!done
  }

  const howToDisconnect = (device: Device) =>
    choose({
      title: t('devices.server.leaveTitle', { address: device.name }),
      description: t('devices.leave.text'),
      options: [
        { value: 'keep', icon: 'pause', label: t('devices.leave.keep'), hint: t('devices.leave.keepHint') },
        { value: 'signOut', icon: 'trash', label: t('devices.leave.signOut'), hint: t('devices.leave.signOutHint') },
      ],
    })

  function letGo(device: Device) {
    const restore = api.hide(device.id)
    toastUndo(t('devices.disconnected', { name: device.name }), {
      commit: () => void attempt(api.remove(device.id), t('common.failed')),
      undo: restore,
    })
  }

  return { scan, rename, allow, share, keepAwake, disconnect }
}
