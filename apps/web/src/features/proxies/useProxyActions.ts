import { computed } from 'vue'

import { useAccounts, useAccountApi } from '@/features/accounts/api'
import { attempt } from '@/shared/api/attempt'
import { countryName } from '@/shared/icons/flags'
import { t } from '@/shared/i18n/text'
import { askText, choose, confirm, type Option } from '@/shared/ui/dialogs'
import { toastDone, toastInfo, toastUndo } from '@/shared/ui/toast'

import { useProxies, useProxyApi, useProxySettings, type Proxy, type ProxyUpdate } from './api'
import { substitutes } from './state'

/** What can be done with proxies; the list, the drawer and the notices use the same. */
export function useProxyActions() {
  const api = useProxyApi()
  const accountApi = useAccountApi()
  const proxies = useProxies()
  const accounts = useAccounts()
  const settings = useProxySettings()

  const usersOf = (proxy: Proxy) => (accounts.data.value ?? []).filter((a) => a.proxy_id === proxy.id)
  const change = (proxy: Proxy, body: ProxyUpdate) => attempt(api.update(proxy.id, body), t('common.failed'))

  const asOption = (proxy: Proxy, from?: Proxy): Option => ({
    value: proxy.id,
    label: proxy.name,
    icon: 'globe',
    country: proxy.exit?.country ?? undefined,
    hint: [
      proxy.exit?.country && countryName(proxy.exit.country),
      proxy.latency_ms !== null && t('time.milliseconds', { value: proxy.latency_ms }),
      from?.exit?.country && proxy.exit?.country === from.exit.country && t('proxies.sameCountry'),
    ]
      .filter(Boolean)
      .join(' · '),
  })

  /** One, or all of them. */
  async function check(proxy?: Proxy) {
    const answer = await attempt(api.check(proxy ? [proxy.id] : null), t('common.failed'))
    if (!answer) return
    const wrong = answer.value.filter((p) => p.state !== 'ok' && p.state !== 'unknown').length
    toastDone(wrong ? t('proxies.checkedWrong', { count: wrong }) : t('proxies.checked'))
  }

  /** A chosen subset of proxies (selected rows or only problem proxies). */
  async function checkMany(ids: readonly string[]): Promise<boolean> {
    if (!ids.length) return false
    const answer = await attempt(api.check([...ids]), t('common.failed'))
    if (!answer) return false
    const wrong = answer.value.filter((p) => p.state !== 'ok' && p.state !== 'unknown').length
    toastDone(wrong ? t('proxies.checkedWrong', { count: wrong }) : t('proxies.checked'))
    return true
  }

  async function acceptExit(proxy: Proxy) {
    if (await attempt(api.acceptExit(proxy.id), t('common.failed'))) toastDone(t('proxies.accepted', { name: proxy.name }))
  }

  async function acceptExitMany(list: readonly Proxy[]): Promise<boolean> {
    const changed = list.filter((p) => p.state === 'changed')
    if (!changed.length) return false
    const work = async () => {
      for (const p of changed) await api.acceptExit(p.id)
    }
    if (!(await attempt(work(), t('common.failed')))) return false
    toastDone(t('proxies.acceptedMany', { count: changed.length }))
    return true
  }

  /** How many accounts go out without a proxy. */
  const direct = computed(() => (accounts.data.value ?? []).filter((a) => !a.proxy_id).length)

  /** Gives each of those the proxy with the fewest accounts. Their vendors then see another address. */
  async function distribute() {
    const sure = await confirm({
      title: t('proxies.distribute'),
      description: t('proxies.distributeText', { count: direct.value }),
      action: t('proxies.distributeDo'),
    })
    if (!sure) return
    const answer = await attempt(api.distribute(), t('common.failed'))
    if (answer) toastDone(t('proxies.distributed', { count: answer.value.accounts }))
  }

  /** Words the server knows as well (`move_to`). */
  const PAUSE = 'pause'
  const DIRECT = 'direct'

  /**
   * Accounts never fall back to the computer's own address by themselves: somebody says where they go, and
   * what new accounts get when it was the default. All of it is asked before anything changes, and the server
   * moves the accounts and deletes the proxy in one step.
   */
  async function remove(proxy: Proxy): Promise<boolean> {
    const current = settings.data.value
    const isDefault = current?.default_proxy_id === proxy.id
    const users = usersOf(proxy)
    if (!isDefault && !users.length) return removeUnused(proxy)

    const next = isDefault ? await chooseNextDefault(proxy) : null
    if (isDefault && next === null) return false
    const target = users.length ? await chooseTarget(proxy, users.length) : undefined
    if (target === null) return false

    const work = async () => {
      if (current && next !== null) await api.saveSettings({ ...current, default_proxy_id: next === DIRECT ? null : next })
      await api.remove(proxy.id, target)
    }
    if (!(await attempt(work(), t('common.failed')))) return false
    toastDone(target === undefined ? t('proxies.removed', { name: proxy.name }) : movedText(target, users.length))
    return true
  }

  function removeUnused(proxy: Proxy): boolean {
    const restore = api.hide(proxy.id)
    toastUndo(t('proxies.removed', { name: proxy.name }), {
      commit: () => void attempt(api.remove(proxy.id), t('common.failed')).then((done) => done || restore()),
      undo: restore,
    })
    return true
  }

  const others = (proxy: Proxy) => substitutes(proxies.data.value ?? [], proxy).map((p) => asOption(p, proxy))

  const chooseNextDefault = (proxy: Proxy) =>
    choose({
      title: t('proxies.nextDefaultTitle'),
      description: t('proxies.nextDefaultHint', { name: proxy.name }),
      options: [...others(proxy), { value: DIRECT, label: t('accounts.direct'), icon: 'laptop', hint: t('proxies.moveDirectHint') }],
    })

  const chooseTarget = (proxy: Proxy, count: number) =>
    choose({
      title: t('proxies.moveTitle', { count }),
      description: t('proxies.moveHint', { name: proxy.name }),
      options: [
        ...others(proxy),
        { value: PAUSE, label: t('proxies.movePause'), icon: 'pause' },
        { value: DIRECT, label: t('proxies.moveDirect'), icon: 'laptop', hint: t('proxies.moveDirectHint') },
      ],
    })

  function movedText(target: string, count: number): string {
    if (target === PAUSE) return t('proxies.movedPause', { count })
    if (target === DIRECT) return t('proxies.movedDirect', { count })
    return t('proxies.movedTo', { count, name: proxies.byId.value.get(target)?.name ?? '' })
  }

  async function rename(proxy: Proxy) {
    const name = await askText({ title: t('common.rename'), value: proxy.name })
    if (name) await change(proxy, { name })
  }

  /** The saved password is never shown again; a new address replaces everything. */
  async function setAddress(proxy: Proxy) {
    const address = await askText({ title: t('proxies.address'), description: t('proxies.addressAgain'), placeholder: t('proxies.addressExample') })
    if (address && (await change(proxy, { address }))) toastDone(t('common.saved'))
  }

  async function setExpiry(proxy: Proxy) {
    const day = await askText({ title: t('proxies.expiry'), description: t('proxies.expiryHint'), value: proxy.expires_on ?? '', type: 'date' })
    if (day !== null) await change(proxy, { expires_on: day || null })
  }

  /** When it cannot connect: its accounts wait, or take another one meanwhile. */
  async function setBackup(proxy: Proxy) {
    const id = await choose({
      title: t('proxies.backupTitle'),
      description: proxy.name,
      options: substitutes(proxies.data.value ?? [], proxy).map((p) => ({ ...asOption(p, proxy), chosen: p.id === proxy.backup_id })),
    })
    if (id) await change(proxy, { on_down: 'backup', backup_id: id })
  }

  async function setDefault() {
    const current = settings.data.value
    if (!current) return
    const id = await choose({
      title: t('proxies.defaultTitle'),
      description: t('proxies.defaultHint'),
      options: [
        { value: DIRECT, label: t('accounts.direct'), icon: 'laptop', hint: t('proxies.moveDirectHint'), chosen: !current.default_proxy_id },
        ...(proxies.data.value ?? []).map((p) => ({ ...asOption(p), chosen: p.id === current.default_proxy_id })),
      ],
    })
    if (id) await attempt(api.saveSettings({ ...current, default_proxy_id: id === DIRECT ? null : id }), t('common.failed'))
  }

  async function makeDefault(proxy: Proxy): Promise<boolean> {
    const current = settings.data.value
    if (!current) return false
    const ok = await attempt(api.saveSettings({ ...current, default_proxy_id: proxy.id }), t('common.failed'))
    if (ok) toastDone(t('proxies.madeDefault', { name: proxy.name }))
    return !!ok
  }

  /** Remove only unused, non-default proxies from a batch selection so accounts never fall back to direct. */
  async function removeUnusedMany(list: readonly Proxy[]): Promise<boolean> {
    const defaultId = settings.data.value?.default_proxy_id
    const idle = list.filter((p) => p.accounts === 0 && p.id !== defaultId)
    const skipped = list.length - idle.length
    if (!idle.length) {
      toastInfo(t('proxies.noIdleSelected'))
      return false
    }
    const work = async () => {
      for (const p of idle) await api.remove(p.id)
    }
    if (!(await attempt(work(), t('common.failed')))) return false
    toastDone(skipped ? t('proxies.removedIdleSkipped', { count: idle.length, skipped }) : t('proxies.removedIdle', { count: idle.length }))
    return true
  }

  /** Exactly these accounts use it afterwards. */
  async function assign(proxy: Proxy, ids: ReadonlySet<string>): Promise<boolean> {
    const before = new Set(usersOf(proxy).map((a) => a.id))
    const added = [...ids].filter((id) => !before.has(id))
    const taken = [...before].filter((id) => !ids.has(id))
    const work = async () => {
      if (added.length) await accountApi.batch({ ids: added, action: 'set_proxy', value: proxy.id })
      if (taken.length) await accountApi.batch({ ids: taken, action: 'set_proxy', value: null })
    }
    if (!(await attempt(work(), t('common.failed')))) return false
    toastDone(t('common.saved'))
    return true
  }

  return {
    usersOf,
    change,
    check,
    checkMany,
    acceptExit,
    acceptExitMany,
    direct,
    distribute,
    remove,
    removeUnusedMany,
    rename,
    setAddress,
    setExpiry,
    setBackup,
    setDefault,
    makeDefault,
    assign,
  }
}
