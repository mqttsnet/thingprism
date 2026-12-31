import { useRouter } from 'vue-router'

import { useSession } from '@/app/auth/session'
import { attempt } from '@/shared/api/attempt'
import { t } from '@/shared/i18n/text'
import { askText, choose, confirm } from '@/shared/ui/dialogs'
import { toastDone } from '@/shared/ui/toast'

import { useTeamApi, useTeamSettings, type CustomRole, type MemberRole, type SharedThing, type TeamGroup, type TeamMember } from './api'
import { limitText, shareName, tokensFrom } from './texts'

const MILLION = 1_000_000
const LIMITS = [20 * MILLION, 40 * MILLION, 120 * MILLION]

/** What an administrator does with the team; members can only leave it. */
export function useTeamActions() {
  const api = useTeamApi()
  const settings = useTeamSettings()
  const session = useSession()
  const router = useRouter()

  /** One of the usual limits, any other, or none; undefined when it was closed. */
  async function askLimit(title: string, current: number | null, first?: { value: string; label: string; hint?: string; chosen?: boolean }) {
    const usual = current === null || LIMITS.includes(current) ? LIMITS : [...LIMITS, current].sort((a, b) => a - b)
    const picked = await choose({
      title,
      description: t('team.limit.hint'),
      options: [
        ...(first ? [first] : []),
        ...usual.map((tokens) => ({ value: String(tokens), label: limitText(tokens), chosen: !first?.chosen && tokens === current })),
        { value: 'none', label: t('team.limit.none'), chosen: !first?.chosen && current === null },
        { value: 'other', label: t('team.limit.other') },
      ],
    })
    if (picked === null) return undefined
    if (picked !== 'other') return picked
    const typed = await askText({
      title,
      description: t('team.limit.typeHint'),
      placeholder: '40M',
      check: (text) => (tokensFrom(text) === null ? t('team.limit.wrong') : null),
    })
    return typed === null ? undefined : String(tokensFrom(typed))
  }
  const tokensOf = (picked: string) => (picked === 'none' ? null : Number(picked))

  async function changeLimit(member: TeamMember) {
    const team = settings.data.value?.member_tokens ?? null
    const picked = await askLimit(t('team.limit.of', { name: member.display_name }), member.limit, {
      value: 'team',
      label: t('team.limit.asTeam'),
      hint: limitText(team),
      chosen: !member.own_limit,
    })
    if (picked === undefined) return
    const body = picked === 'team' ? { own: false, tokens: null } : { own: true, tokens: tokensOf(picked) }
    if (await attempt(api.setLimit(member.user_id, body), t('common.failed'))) toastDone(t('common.saved'))
  }

  async function changeTeamLimit() {
    if (!settings.data.value) return
    const picked = await askLimit(t('team.settings.limit'), settings.data.value.member_tokens ?? null)
    if (picked !== undefined) await attempt(api.saveSettings({ ...settings.data.value, member_tokens: tokensOf(picked) }), t('common.failed'))
  }

  async function changeRole(member: TeamMember, roles: readonly MemberRole[], customRoles: readonly CustomRole[] = []) {
    const options = [
      ...roles.map((r) => ({
        value: r,
        label: t(`roles.${r}`),
        hint: t(`team.roleHint.${r}`),
        chosen: !member.custom_role_id && r === member.role,
      })),
      ...customRoles.map((cr) => ({
        value: `custom:${cr.id}`,
        label: cr.name,
        hint: cr.description || t('team.customRole.permissionCount', { count: cr.permissions.length }),
        chosen: member.custom_role_id === cr.id,
      })),
    ]
    const next = await choose({ title: t('team.pickRole', { name: member.display_name }), options })
    if (!next) return
    if (next.startsWith('custom:')) {
      const roleId = next.slice('custom:'.length)
      if (roleId === member.custom_role_id) return
      const picked = customRoles.find((cr) => cr.id === roleId)
      const baseRole: MemberRole = member.role === 'owner' ? 'member' : member.role
      const done = await attempt(api.setRole(member.user_id, baseRole, roleId), t('common.failed'))
      if (done) toastDone(t('team.roleChanged', { name: member.display_name, role: picked?.name ?? '' }))
      return
    }
    if (!member.custom_role_id && next === member.role) return
    const done = await attempt(api.setRole(member.user_id, next as MemberRole, null), t('common.failed'))
    if (done) toastDone(t('team.roleChanged', { name: member.display_name, role: t(`roles.${next}`) }))
  }

  async function deleteGroup(group: TeamGroup) {
    const sure = await confirm({
      title: t('team.group.removeTitle', { name: group.name }),
      description: t('team.group.removeText'),
      action: t('team.group.remove'),
    })
    if (sure && (await attempt(api.deleteGroup(group.id), t('common.failed')))) toastDone(t('team.group.removed'))
  }

  async function toggleGroupShare(group: TeamGroup, thing: SharedThing, shared: boolean) {
    const names = { name: group.name, thing: shareName(thing) }
    const done = await attempt(
      api.changeGroupShare(group.id, { kind: thing.kind, target_id: thing.target_id, shared }),
      t('common.failed'),
    )
    if (done) toastDone(t(shared ? 'team.share.given' : 'team.share.taken', names))
  }

  async function deleteCustomRole(role: CustomRole) {
    const sure = await confirm({
      title: t('team.customRole.removeTitle', { name: role.name }),
      description: t('team.customRole.removeText'),
      action: t('team.customRole.remove'),
    })
    if (sure && (await attempt(api.deleteCustomRole(role.id), t('common.failed')))) toastDone(t('team.customRole.removed'))
  }

  async function share(thing: SharedThing, member: Pick<TeamMember, 'user_id' | 'display_name'>, shared: boolean) {
    const names = { name: member.display_name, thing: shareName(thing) }
    if (!shared && thing.kind === 'seat') {
      const sure = await confirm({ title: t('team.share.takeSeat', names), description: t('team.share.takeSeatText'), action: t('team.share.take') })
      if (!sure) return
    }
    const done = await attempt(api.share({ kind: thing.kind, target_id: thing.target_id, user_id: member.user_id, shared }), t('common.failed'))
    if (done) toastDone(t(shared ? 'team.share.given' : 'team.share.taken', names))
  }

  async function removeSeats(thing: SharedThing) {
    const sure = await confirm({ title: t('team.seat.removeTitle', { name: thing.name }), description: t('team.seat.removeText'), action: t('team.seat.remove') })
    if (sure && thing.target_id && (await attempt(api.removeSeats(thing.target_id), t('common.failed')))) toastDone(t('team.seat.removed'))
  }

  async function leave(team: string) {
    const sure = await confirm({ title: t('team.leave.title', { team }), description: t('team.leave.text'), action: t('team.leave.action') })
    if (!sure || !(await attempt(api.leave(), t('common.failed')))) return
    await session.load()
    await router.replace('/')
    toastDone(t('team.leave.done', { team }))
  }

  return { settings, changeLimit, changeTeamLimit, changeRole, share, removeSeats, deleteGroup, toggleGroupShare, deleteCustomRole, leave }
}
