import { useDeviceApi, useDevices } from '@/features/devices/api'
import { compatibleCliProviders } from '@/features/devices/cliTools'
import { useProxies } from '@/features/proxies/api'
import { usePools } from '@/features/pools/api'
import { attempt } from '@/shared/api/attempt'
import { reasonText } from '@/shared/i18n/reasons'
import { t } from '@/shared/i18n/text'
import { askText, choose, splitWords, type Option } from '@/shared/ui/dialogs'
import { toastDone, toastError, toastUndo } from '@/shared/ui/toast'

import { useAccountApi, type Account, type AccountBatch, type AccountUpdate } from './api'
import { askModelNames } from './modelNames'
import { leadWindow } from './quota'
import { enumOptionsOf } from './signInForm'
import { ignoresProxy, ignoresProxyText, useVendors } from './vendors'

/**
 * What can be done with accounts, one or many at a time. The row menu, the batch bar and the drawer
 * call these, so each action asks, answers and undoes the same way everywhere.
 */
export function useAccountActions() {
  const api = useAccountApi()
  const deviceApi = useDeviceApi()
  const devices = useDevices()
  const pools = usePools()
  const proxies = useProxies()
  const { providers, providerName, providerById, providerIcon } = useVendors()

  const change = (account: Account, body: AccountUpdate) => attempt(api.update(account.id, body), t('common.failed'))

  /** Accounts the server left out are said with the reason; the rest went through. */
  async function changeMany(list: readonly Account[], action: AccountBatch['action'], value: string | null = null) {
    const answer = await attempt(api.batch({ ids: list.map((a) => a.id), action, value }), t('common.failed'))
    const skipped = answer?.value.skipped ?? []
    if (skipped.length) toastError(t('accounts.skipped', { count: skipped.length, reason: reasonText(skipped[0]!.reason) }))
    return answer && answer.value.done.length > 0 ? answer : undefined
  }

  /** One name, or how many: the line under the title of a question. */
  const about = (list: readonly Account[]) =>
    list.length === 1 ? list[0]!.name : t('accounts.accountsCount', { count: list.length })

  /** Pools for these accounts: those of their tool, or of the gateway when all are API keys. */
  function poolOptions(list: readonly Account[]): Option[] {
    const provider = list[0]?.provider
    const gateway = list.every((a) => a.kind === 'api')
    const sameTool = list.every((a) => a.provider === provider)
    const fitting = (pools.data.value ?? []).filter((p) => (gateway ? p.use === 'gateway' : sameTool && p.provider === provider))
    return [
      ...fitting.map((p) => ({
        value: p.id,
        label: p.name,
        icon: 'pool',
        hint: t('accounts.accountsCount', { count: p.members.length }),
        chosen: list.length === 1 && list[0]!.pool_id === p.id,
      })),
      { value: '', label: t('accounts.noPool'), icon: 'x' },
    ]
  }

  async function setPool(list: readonly Account[]): Promise<boolean> {
    const options = poolOptions(list)
    const description = options.length > 1 ? about(list) : t('accounts.onePoolKind')
    const pool = await choose({ title: t('accounts.pickPool'), description, options })
    if (pool === null) return false
    const done = await changeMany(list, 'set_pool', pool || null)
    if (done) toastDone(t('accounts.poolChanged'))
    return !!done
  }

  async function setProxy(list: readonly Account[]): Promise<boolean> {
    const current = list.length === 1 ? list[0]!.proxy_id : undefined
    const options: Option[] = [
      { value: '', label: t('accounts.direct'), icon: 'globe', chosen: current === null },
      ...(proxies.data.value ?? []).map((p) => ({
        value: p.id,
        label: p.name,
        icon: 'globe',
        country: (p.pending_exit ?? p.exit)?.country ?? undefined,
        hint: p.state === 'ok' && p.latency_ms !== null ? t('time.milliseconds', { value: p.latency_ms }) : t(`accounts.proxyState.${p.state}`),
        chosen: current === p.id,
      })),
    ]
    const deaf = list.flatMap((a) => a.logins.map((l) => providerById.value.get(l.provider))).find(ignoresProxy)
    const proxyId = await choose({ title: t('accounts.pickProxy'), description: deaf ? ignoresProxyText(deaf) : about(list), options })
    if (proxyId === null) return false
    const done = await changeMany(list, 'set_proxy', proxyId || null)
    if (!done) return false
    const proxy = proxies.byId.value.get(proxyId)?.name ?? t('accounts.direct')
    toastDone(
      list.length === 1
        ? t('accounts.proxyChanged', { name: list[0]!.name, proxy })
        : t('accounts.proxiesChanged', { count: list.length }),
    )
    return true
  }

  async function setTags(account: Account) {
    const text = await askText({
      title: t('accounts.tagsTitle'),
      description: t('accounts.commaHint'),
      value: account.tags.join(', '),
      placeholder: t('accounts.tagsExample'),
    })
    if (text !== null) await change(account, { tags: splitWords(text) })
  }

  async function addTag(list: readonly Account[]): Promise<boolean> {
    const tag = await askText({ title: t('accounts.addTag'), description: about(list), placeholder: t('accounts.tagsExample') })
    return tag ? !!(await changeMany(list, 'add_tag', tag)) : false
  }

  async function removeTag(list: readonly Account[]): Promise<boolean> {
    const counts = new Map<string, number>()
    for (const a of list) for (const tag of a.tags) counts.set(tag, (counts.get(tag) ?? 0) + 1)
    if (!counts.size) return false
    const options: Option[] = [...counts.entries()]
      .sort((a, b) => b[1] - a[1] || a[0].localeCompare(b[0]))
      .map(([tag, count]) => ({ value: tag, label: tag, icon: 'tag', hint: t('accounts.accountsCount', { count }) }))
    const picked = await choose({ title: t('accounts.removeTagTitle'), description: about(list), options })
    return picked ? !!(await changeMany(list, 'remove_tag', picked)) : false
  }

  async function setExpiry(account: Account) {
    const text = await askText({
      title: t('accounts.expiryTitle'),
      description: t('accounts.expiryHint'),
      value: account.expires_on ?? '',
      placeholder: 'YYYY-MM-DD',
      check: (value) => (value === '' || /^\d{4}-\d{2}-\d{2}$/.test(value) ? null : t('accounts.expiryWrong')),
    })
    if (text !== null) await change(account, { expires_on: text || null })
  }

  /** Empty: nothing is said. The amount is in the currency of the service, as the balance itself. */
  async function setBalanceAlert(account: Account) {
    const text = await askText({
      title: t('accounts.balanceAlert.title'),
      description: t('accounts.balanceAlert.hint', { amount: leadWindow(account)?.amount ?? t('common.unknown') }),
      value: account.balance_alert?.toString() ?? '',
      placeholder: t('accounts.balanceAlert.example'),
      check: (value) => (value === '' || Number(value) > 0 ? null : t('accounts.balanceAlert.wrong')),
    })
    if (text !== null) await change(account, { balance_alert: text ? Number(text) : null })
  }

  async function setNote(account: Account) {
    const note = await askText({
      title: t('accounts.noteTitle'),
      description: account.name,
      value: account.note,
      placeholder: t('accounts.noteHint'),
      long: true,
    })
    if (note !== null) await change(account, { note })
  }

  async function setProtocol(account: Account) {
    const provider = providerById.value.get(account.provider)
    const field = provider ? enumOptionsOf(provider).find((f) => f.key === 'speaks') : undefined
    if (!field) return
    const current = typeof account.options?.speaks === 'string' ? account.options.speaks : field.defaultValue
    const picked = await choose({
      title: t('accounts.protocolTitle'),
      description: account.name,
      options: field.values.map((value) => ({
        value,
        label: t(`signIn.protocols.${value}`),
        icon: 'sliders',
        chosen: value === current,
      })),
    })
    if (!picked || picked === current) return
    if (await change(account, { options: { ...(account.options ?? {}), speaks: picked } })) {
      toastDone(t('accounts.protocolChanged'))
    }
  }

  /** Answers whether there are names now. */
  async function typeModels(account: Pick<Account, 'id' | 'name'>, before: readonly string[] = []): Promise<boolean> {
    const names = await askModelNames(account.name, before)
    if (!names || !(await attempt(api.update(account.id, { models: names }), t('common.failed')))) return false
    toastDone(t('accounts.models.saved'))
    return names.length > 0
  }

  function canApplyToCli(account: Account | null | undefined): boolean {
    if (!account || account.kind !== 'api') return false
    const ownDevices = (devices.data.value ?? []).filter((d) => d.own && d.online && !d.container)
    if (!ownDevices.length) return false
    return compatibleCliProviders(account, providerById.value.get(account.provider), providers.value).length > 0
  }

  async function applyToCli(account: Account) {
    const targets = compatibleCliProviders(account, providerById.value.get(account.provider), providers.value)
    if (!targets.length) return
    const ownOnline = (devices.data.value ?? []).filter((d) => d.own && d.online && !d.container)
    const device = ownOnline.find((d) => d.is_this) ?? ownOnline[0]
    if (!device) {
      toastError(t('signIn.noComputer'))
      return
    }
    const installedById = new Map(device.tools.filter((tool) => tool.mode === 'cli').map((tool) => [tool.provider, tool]))
    const ordered = [...targets].sort((a, b) => Number(installedById.has(b.id)) - Number(installedById.has(a.id)))
    const cliId = await choose({
      title: t('accounts.applyCliTitle', { name: account.name }),
      description: t('accounts.applyCliHint', { device: device.name }),
      options: ordered.map((cli) => {
        const installed = installedById.get(cli.id)
        const hint = installed
          ? [installed.version ? `v${installed.version}` : t('accounts.cliInstalled'), installed.path].filter(Boolean).join(' · ')
          : t('devices.cli.notInstalled')
        return { value: cli.id, label: cli.name, icon: providerIcon(cli.id) ?? 'run', hint }
      }),
    })
    if (!cliId) return
    const res = await attempt(deviceApi.applyToolAccount(device.id, cliId, { account_id: account.id }), t('common.failed'))
    if (res) {
      toastDone(t('devices.cli.switched', { account: res.value.account_name, tool: providerName(cliId), path: res.value.config_path }))
    }
  }

  async function makeDefault(account: Account) {
    const workLogin = account.logins.find((l) => l.use === 'work')
    const targetId = workLogin?.account_id ?? account.id
    const toolId = workLogin?.provider ?? account.provider
    if (await attempt(api.makeDefault(targetId), t('common.failed'))) {
      toastDone(t('accounts.madeDefault', { tool: providerName(toolId), name: account.name }))
    }
  }

  async function togglePaused(account: Account) {
    const pause = account.status !== 'paused'
    if (await change(account, { paused: pause })) {
      toastDone(t(pause ? 'accounts.pausedOne' : 'accounts.resumedOne', { name: account.name }))
    }
  }

  async function pause(list: readonly Account[]): Promise<boolean> {
    const done = await changeMany(list, 'pause')
    if (done) toastDone(t('accounts.pausedMany', { count: list.length }))
    return !!done
  }

  async function resume(list: readonly Account[]): Promise<boolean> {
    const done = await changeMany(list, 'resume')
    if (done) toastDone(t('accounts.resumedMany', { count: list.length }))
    return !!done
  }

  async function wake(list: readonly Account[]): Promise<boolean> {
    const done = await changeMany(list, 'wake')
    if (done) toastDone(t('accounts.wokeMany', { count: list.length }))
    return !!done
  }

  async function wakeOne(account: Account, model?: string) {
    if (await attempt(api.wake(account.id, model), t('common.failed'))) {
      toastDone(t('accounts.wokeOne', { name: model ? `${account.name} · ${model}` : account.name }))
    }
  }

  async function refresh(list: readonly Account[]): Promise<boolean> {
    const done = await changeMany(list, 'refresh')
    if (done) toastDone(t('accounts.refreshed'))
    return !!done
  }

  /** Off the page at once; really removed when it can no longer be taken back. */
  function remove(list: readonly Account[]) {
    const restore = api.hide(list.map((a) => a.id))
    toastUndo(t('accounts.removed', { count: list.length }), {
      commit: () => void changeMany(list, 'delete'),
      undo: restore,
    })
  }

  return {
    change,
    setPool,
    setProxy,
    setTags,
    addTag,
    removeTag,
    setExpiry,
    setBalanceAlert,
    setNote,
    setProtocol,
    typeModels,
    canApplyToCli,
    applyToCli,
    makeDefault,
    togglePaused,
    pause,
    resume,
    wake,
    wakeOne,
    refresh,
    remove,
  }
}
