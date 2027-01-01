import { useAccounts } from '@/features/accounts/api'
import { useVendors } from '@/features/accounts/vendors'
import { attempt } from '@/shared/api/attempt'
import { labelText } from '@/shared/i18n/reasons'
import { t } from '@/shared/i18n/text'
import { choose, confirm } from '@/shared/ui/dialogs'
import { toastDone, toastUndo } from '@/shared/ui/toast'

import { useGatewayApi, type Gateway, type GatewayApp, type GatewayAppUpdate, type GatewayModel } from './api'

/** What can be done with the gateway, its applications and its models. */
export function useGatewayActions() {
  const api = useGatewayApi()
  const accounts = useAccounts()
  const { providerIcon } = useVendors()

  const configure = (gateway: Gateway, fields: Partial<Pick<Gateway, 'enabled' | 'scope'>>) =>
    attempt(api.update({ enabled: gateway.enabled, scope: gateway.scope, ...fields }), t('common.failed'))

  async function changeApp(app: GatewayApp, body: GatewayAppUpdate): Promise<boolean> {
    const done = await attempt(api.updateApp(app.id, body), t('common.failed'))
    if (done) toastDone(t('common.saved'))
    return !!done
  }

  /** Its key stops at once: that is what somebody wants who does this. It can be put back for ten minutes. */
  async function disconnect(app: GatewayApp) {
    if (!(await attempt(api.removeApp(app.id), t('common.failed')))) return
    toastUndo(t('gateway.disconnected', { name: labelText(app.name) }), {
      commit: () => undefined,
      undo: () => void attempt(api.restoreApp(app.id), t('common.failed')),
    })
  }

  /** Answers the new key, which is shown only now. */
  async function rotate(app: GatewayApp): Promise<string | null> {
    const sure = await confirm({ title: t('gateway.rotateTitle', { name: labelText(app.name) }), description: t('gateway.rotateHint'), action: t('gateway.rotate') })
    const answer = sure ? await attempt(api.rotateKey(app.id), t('common.failed')) : undefined
    return answer?.value.key ?? null
  }

  const setModel = (model: GatewayModel, enabled: boolean) => attempt(api.updateModel(model.name, { enabled }), t('common.failed'))

  /** 换先后顺序: whoever is picked goes first, the others keep their order. */
  async function setFirst(model: GatewayModel) {
    const nameOf = (id: string, name: string) => accounts.byId.value.get(id)?.name ?? name
    const first = await choose({
      title: t('gateway.firstTitle', { model: model.name }),
      description: t('gateway.firstHint'),
      options: model.order.map((s, i) => ({ value: s.account_id, label: nameOf(s.account_id, s.account_name), icon: providerIcon(s.provider), chosen: i === 0 })),
    })
    if (!first) return
    const ids = model.order.map((s) => s.account_id)
    const order = [first, ...ids.filter((id) => id !== first)]
    if (await attempt(api.updateModel(model.name, { order }), t('common.failed'))) {
      const step = model.order.find((s) => s.account_id === first)
      toastDone(t('gateway.firstIs', { model: model.name, name: step ? nameOf(step.account_id, step.account_name) : '' }))
    }
  }

  async function removeAlias(model: GatewayModel) {
    if (await attempt(api.removeAlias(model.name), t('common.failed'))) toastDone(t('gateway.aliasRemoved', { name: model.name }))
  }

  return { configure, changeApp, disconnect, rotate, setModel, setFirst, removeAlias }
}
