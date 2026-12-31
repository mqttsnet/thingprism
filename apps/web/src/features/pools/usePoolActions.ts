import { attempt } from '@/shared/api/attempt'
import { t } from '@/shared/i18n/text'
import { askText } from '@/shared/ui/dialogs'
import { toastDone, toastUndo } from '@/shared/ui/toast'

import { usePoolApi, type Pool, type PoolMember, type PoolMemberIn, type PoolSettings } from './api'
import { memberIn } from './order'

/** What can be done with a pool; every place that offers one of these does it the same way. */
export function usePoolActions() {
  const api = usePoolApi()

  const change = (pool: Pool, body: PoolSettings) => attempt(api.update(pool.id, body), t('common.failed'))
  const setMembers = (pool: Pool, members: readonly PoolMemberIn[]) => attempt(api.setMembers(pool.id, members.map(memberIn)), t('common.failed'))

  /** Shown at once; the server's answer or its refusal follows. */
  function setOrder(pool: Pool, members: PoolMember[]) {
    api.preview(pool.id, members)
    return setMembers(pool, members)
  }

  const changeMember = (pool: Pool, member: PoolMember, fields: Partial<PoolMemberIn>) =>
    setMembers(
      pool,
      pool.members.map((m) => (m.account_id === member.account_id ? { ...m, ...fields } : m)),
    )

  async function setLimit(pool: Pool, member: PoolMember, name: string) {
    const answer = await askText({
      title: t('pools.limitTitle', { name }),
      description: t('pools.limitHint'),
      value: member.limit_five_hour?.toString() ?? '',
      placeholder: t('pools.limitExample'),
      check: (value) => (/^\d{0,3}$/.test(value) && Number(value) <= 100 ? null : t('pools.limitRange')),
    })
    if (answer !== null) await changeMember(pool, member, { limit_five_hour: answer === '' ? null : Number(answer) })
  }

  async function setWeight(pool: Pool, member: PoolMember, name: string) {
    const answer = await askText({
      title: t('pools.weightTitle', { name }),
      description: t('pools.weightHint'),
      value: String(member.weight ?? 1),
      placeholder: '1–10',
      check: (value) => (/^\d{1,2}$/.test(value) && Number(value) >= 1 && Number(value) <= 10 ? null : t('pools.weightRange')),
    })
    if (answer !== null) await changeMember(pool, member, { weight: Number(answer) })
  }

  async function setConcurrency(pool: Pool, member: PoolMember, name: string) {
    const answer = await askText({
      title: t('pools.concurrencyTitle', { name }),
      description: t('pools.concurrencyHint'),
      value: member.max_concurrency?.toString() ?? '',
      placeholder: t('pools.concurrencyExample'),
      check: (value) =>
        value === '' || (/^\d{1,3}$/.test(value) && Number(value) >= 1 && Number(value) <= 500)
          ? null
          : t('pools.concurrencyRange'),
    })
    if (answer !== null) await changeMember(pool, member, { max_concurrency: answer === '' ? null : Number(answer) })
  }

  /** Out of the pool at once; the account stays. The server hears of it when it is not taken back. */
  function removeMember(pool: Pool, member: PoolMember, name: string) {
    const rest = pool.members.filter((m) => m.account_id !== member.account_id)
    api.preview(pool.id, rest)
    toastUndo(t('pools.memberRemoved', { name }), {
      commit: () => void setMembers(pool, rest),
      undo: () => api.preview(pool.id, pool.members),
    })
  }

  async function pin(pool: Pool, accountId: string | null, name: string) {
    if (!(await attempt(api.pin(pool.id, accountId), t('common.failed')))) return
    toastDone(accountId ? t('pools.pinned', { name }) : t('pools.unpinned'))
  }

  async function rename(pool: Pool) {
    const name = await askText({ title: t('common.rename'), value: pool.name })
    if (name) await change(pool, { name })
  }

  /** Its accounts stay; windows that use it go on with the account they have. */
  function remove(pool: Pool) {
    const restore = api.hide(pool.id)
    toastUndo(t('pools.removed', { name: pool.name }), {
      commit: () => void attempt(api.remove(pool.id), t('common.failed')),
      undo: restore,
    })
  }

  async function revert(pool: Pool, eventId: string, name: string) {
    if (await attempt(api.revert(pool.id, eventId), t('common.failed'))) toastDone(t('pools.reverted', { name }))
  }

  return { change, setMembers, setOrder, changeMember, setLimit, setWeight, setConcurrency, removeMember, pin, rename, remove, revert }
}
