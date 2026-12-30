import { attempt } from '@/shared/api/attempt'
import { reasonText } from '@/shared/i18n/reasons'
import { t } from '@/shared/i18n/text'
import { copyText } from '@/shared/lib/clipboard'
import { openExternal } from '@/shared/lib/openExternal'
import { askText } from '@/shared/ui/dialogs'
import { toastDone, toastError, toastInfo, toastUndo } from '@/shared/ui/toast'

import { useToolkitApi, type Kind, type ToolkitDetail, type ToolkitItem } from './api'
import { originText } from './kinds'

/** What can be done with skills, servers and rules. */
export function useToolkitActions() {
  const api = useToolkitApi()

  const enable = (item: ToolkitItem, provider: string, on: boolean) => attempt(api.enable(item.id, provider, on), t('common.failed'))

  /** All of a column at once; undoing touches only what this changed. */
  async function enableColumn(kind: Kind, provider: { id: string; name: string }, on: boolean) {
    const answer = await attempt(api.enableColumn(kind, provider.id, on), t('common.failed'))
    if (!answer) return
    const { changed, failed } = answer.value
    if (failed[0]) toastError(t('toolkit.someFailed', { count: failed.length, reason: reasonText(failed[0].reason) }))
    else {
      const undo = async () => {
        for (const id of changed) await attempt(api.enable(id, provider.id, !on), t('common.failed'))
      }
      const action = changed.length ? { label: t('common.undo'), run: () => void undo() } : undefined
      toastDone(t(on ? 'toolkit.columnOn' : 'toolkit.columnOff', { tool: provider.name }), action)
    }
  }

  async function upgrade(items: readonly ToolkitItem[]) {
    let done = 0
    for (const item of items) if (await attempt(api.upgrade(item.id), t('common.failed'))) done += 1
    const [only] = items
    if (done) toastDone(items.length === 1 && only ? t('toolkit.updated', { name: only.name, version: only.update_to ?? '' }) : t('toolkit.updatedAll', { count: done }))
  }

  /** The other tools' form wins; the odd one out keeps a copy of what it had. */
  async function unify(item: ToolkitItem) {
    if (await attempt(api.unify(item.id), t('common.failed'))) toastDone(t('toolkit.unified', { name: item.name }))
  }

  /** On the server's own page. A browser may not have let it open, so the notice can open it too. */
  async function signIn(item: ToolkitItem) {
    const page = await attempt(api.signIn(item.id), t('common.failed'))
    if (!page) return
    const open = () => openExternal(page.value.url)
    open()
    toastInfo(t('toolkit.signInOpened', { name: item.name }), { label: t('toolkit.openPage'), run: open })
  }

  async function signOut(item: ToolkitItem) {
    if (await attempt(api.signOut(item.id), t('common.failed'))) toastDone(t('toolkit.signedOut', { name: item.name }))
  }

  function result(item: ToolkitItem) {
    if (item.status === 'ok') toastDone(t('toolkit.works', { name: item.name, count: item.tools.length }))
    else toastInfo(reasonText(item.status_reason) || t(`toolkit.status.${item.status}`))
  }

  async function test(item: ToolkitItem) {
    const answer = await attempt(api.test(item.id), t('common.failed'))
    if (answer) result(answer.value)
  }

  /** Several at once would start as many programs; one after the other is quick enough. */
  async function testAll(items: readonly ToolkitItem[]) {
    const wrong: string[] = []
    for (const item of items) {
      const answer = await attempt(api.test(item.id), t('common.failed'))
      if (!answer || answer.value.status !== 'ok') wrong.push(item.name)
    }
    if (wrong.length) toastInfo(t('toolkit.checkedWrong', { count: wrong.length }))
    else toastDone(t('toolkit.checked'))
  }

  function remove(item: ToolkitItem) {
    const restore = api.hide(item.id)
    toastUndo(t('toolkit.removed', { name: item.name }), {
      commit: () => void attempt(api.remove(item.id), t('common.failed')),
      undo: restore,
    })
  }

  /** What another program owns stays there; here it is only switched off everywhere. */
  async function disable(item: ToolkitItem) {
    for (const provider of item.enabled_for) if (!item.fixed_for.includes(provider)) await enable(item, provider, false)
    toastDone(t('toolkit.disabled', { name: item.name, owner: item.managed_by ? originText(item.managed_by) : '' }))
  }

  async function edit(item: ToolkitDetail) {
    const content = await askText({ title: t('toolkit.editTitle', { name: item.name }), value: item.content ?? '', long: true })
    if (content !== null && (await attempt(api.update(item.id, { content }), t('common.failed')))) toastDone(t('common.saved'))
  }

  /** Fetch a rule's full text and edit it directly from a card or row. */
  async function editRule(item: ToolkitItem) {
    const detail = await attempt(api.read(item.id), t('common.failed'))
    if (detail) await edit(detail.value)
  }

  /** Switch every non-fixed tool for one item on or off. */
  async function enableItemAll(item: ToolkitItem, toolIds: readonly string[], on: boolean) {
    const targets = toolIds.filter((id) => !item.fixed_for.includes(id) && item.enabled_for.includes(id) !== on)
    for (const provider of targets) await enable(item, provider, on)
  }

  async function copyContent(text: string) {
    if (await copyText(text)) toastDone(t('ui.copied', { name: t('toolkit.content') }))
    else toastError(t('ui.copyBlocked'))
  }

  const setTool = (item: ToolkitItem, name: string, enabled: boolean) =>
    attempt(api.update(item.id, { tools: item.tools.map((tool) => (tool.name === name ? { ...tool, enabled } : tool)) }), t('common.failed'))
  const setPublic = (item: ToolkitItem, on: boolean) => attempt(api.update(item.id, { public: on }), t('common.failed'))

  return { enable, enableColumn, enableItemAll, upgrade, unify, signIn, signOut, test, testAll, remove, disable, edit, editRule, copyContent, setTool, setPublic }
}
