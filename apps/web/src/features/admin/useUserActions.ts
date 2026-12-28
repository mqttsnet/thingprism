import { useQueryClient } from '@tanstack/vue-query'
import { computed } from 'vue'

import { LEAST_PASSWORD } from '@/app/auth/newPassword'
import { useSession } from '@/app/auth/session'
import type { PlatformRole } from '@/app/navigation'
import { attempt } from '@/shared/api/attempt'
import { t } from '@/shared/i18n/text'
import type { MenuAction } from '@/shared/ui/ActionMenu.vue'
import { askText, choose, confirm } from '@/shared/ui/dialogs'
import { dateTimeText } from '@/shared/lib/time'
import { toastDone } from '@/shared/ui/toast'

import { approveUser, createUserWorkspace, rejectUser, resetUserMfa, sendPasswordLink, setUserPassword, updateUser, useCanSendLinks, type AdminUser } from './api'

export const PLATFORM_ROLES: readonly PlatformRole[] = ['user', 'admin', 'superadmin']

/**
 * What an administrator does with a user. None of it opens a workspace's content. Administrators look
 * after plain users, the super administrator after everybody but themselves.
 */
export function useUserActions() {
  const session = useSession()
  const client = useQueryClient()
  const canSendLinks = useCanSendLinks()
  const isSuperadmin = computed(() => session.user?.platform_role === 'superadmin')

  const manageable = (user: AdminUser) => user.id !== session.user?.id && (isSuperadmin.value || user.platform_role === 'user')

  async function run(work: Promise<unknown>, done: string): Promise<boolean> {
    const result = await attempt(work, t('common.failed'))
    void client.invalidateQueries({ queryKey: ['admin-users'] })
    void client.invalidateQueries({ queryKey: ['admin-workspaces'] })
    if (result) toastDone(done)
    return !!result
  }

  const names = (user: AdminUser) => ({ name: user.display_name })
  const approve = (user: AdminUser) => run(approveUser(user.id), t('admin.user.approved', names(user)))
  const enable = (user: AdminUser) => run(updateUser(user.id, { status: 'active' }), t('admin.user.enabled', names(user)))

  async function reject(user: AdminUser) {
    const sure = await confirm({ title: t('admin.user.rejectTitle', names(user)), description: t('admin.user.rejectText'), action: t('admin.user.reject') })
    if (sure) await run(rejectUser(user.id), t('admin.user.rejected', names(user)))
  }

  async function disable(user: AdminUser) {
    const sure = await confirm({ title: t('admin.user.disableTitle', names(user)), description: t('admin.user.disableText'), action: t('admin.user.disable') })
    if (sure) await run(updateUser(user.id, { status: 'disabled' }), t('admin.user.disabled', names(user)))
  }

  /**
   * The person chooses the password, by a link only they get: whoever knows somebody's password can be them.
   * Only the super administrator, who runs the server, may also set one.
   */
  async function resetPassword(user: AdminUser) {
    if (!isSuperadmin.value) return canSendLinks.value ? askToSendLink(user) : explainNoLinks(user)
    const way = canSendLinks.value ? await howToReset(user) : 'set'
    if (way === 'link') await sendLink(user)
    if (way === 'set') await setPassword(user)
  }

  const howToReset = (user: AdminUser) =>
    choose({
      title: t('admin.user.passwordTitle', names(user)),
      options: (['link', 'set'] as const).map((value) => ({ value, label: t(`admin.user.passwordWay.${value}`), hint: t(`admin.user.passwordWayHint.${value}`) })),
    })

  async function askToSendLink(user: AdminUser) {
    const sure = await confirm({ title: t('admin.user.passwordTitle', names(user)), description: t('admin.user.linkText'), action: t('admin.user.sendLink') })
    if (sure) await sendLink(user)
  }

  const explainNoLinks = (user: AdminUser) =>
    confirm({ title: t('admin.user.passwordTitle', names(user)), description: t('admin.user.noLinks'), action: t('admin.user.understood') })

  async function sendLink(user: AdminUser) {
    const sent = await attempt(sendPasswordLink(user.id), t('common.failed'))
    if (sent) toastDone(t('admin.user.linkSent', { time: dateTimeText(sent.value.expires_at), ...names(user) }))
  }

  async function setPassword(user: AdminUser) {
    const password = await askText({
      title: t('admin.user.passwordTitle', names(user)),
      description: t('admin.user.passwordText'),
      placeholder: t('auth.newPassword'),
      type: 'password',
      action: t('admin.user.reset'),
      check: (value) => (value.length < LEAST_PASSWORD ? t('account.password.tooShort', { count: LEAST_PASSWORD }) : null),
    })
    if (password) await run(setUserPassword(user.id, password), t('admin.user.passwordReset', names(user)))
  }

  /** The second step stays with the super administrator: with the password, one role could take over an account. */
  async function resetTwoStep(user: AdminUser) {
    const sure = await confirm({ title: t('admin.user.twoStepTitle', names(user)), description: t('admin.user.twoStepText'), action: t('admin.user.reset') })
    if (sure) await run(resetUserMfa(user.id), t('admin.user.twoStepReset', names(user)))
  }

  async function addWorkspace(user: AdminUser) {
    const name = await askText({
      title: t('admin.user.workspaceTitle', names(user)),
      description: t('admin.user.workspaceText'),
      value: t('admin.user.workspaceName', names(user)),
      action: t('admin.user.create'),
    })
    if (name) await run(createUserWorkspace(user.id, name), t('admin.user.workspaceMade', { workspace: name, ...names(user) }))
  }

  async function changeRole(user: AdminUser) {
    const role = await choose({
      title: t('admin.user.roleTitle', names(user)),
      description: t('admin.user.roleText'),
      options: PLATFORM_ROLES.map((value) => ({
        value,
        label: t(`platformRoles.${value}`),
        hint: t(`admin.user.roleHint.${value}`),
        chosen: value === user.platform_role,
      })),
    })
    if (!role || role === user.platform_role) return
    await run(updateUser(user.id, { platform_role: role as PlatformRole }), t('admin.user.roleChanged', { role: t(`platformRoles.${role}`), ...names(user) }))
  }

  const menu = (user: AdminUser): MenuAction[] => [
    user.status === 'active'
      ? { key: 'disable', icon: 'pause', label: t('admin.user.disable'), run: () => void disable(user) }
      : { key: 'enable', icon: 'play', label: t('admin.user.enable'), run: () => void enable(user) },
    { key: 'password', icon: 'key', label: t('admin.user.resetPassword'), run: () => void resetPassword(user) },
    { key: 'workspace', icon: 'plus', label: t('admin.user.addWorkspace'), run: () => void addWorkspace(user) },
    ...(isSuperadmin.value && user.mfa_enabled
      ? [{ key: 'two-step', icon: 'lock', label: t('admin.user.resetTwoStep'), run: () => void resetTwoStep(user) }]
      : []),
    ...(isSuperadmin.value ? [{ key: 'role', icon: 'team', label: t('admin.user.changeRole'), run: () => void changeRole(user) }] : []),
  ]

  return { isSuperadmin, canSendLinks, manageable, approve, reject, menu }
}
