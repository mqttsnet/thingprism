import type { Schemas } from '@/shared/api/client'

/**
 * Workspace roles and platform roles, and how they compare. Kept apart from the navigation (which
 * needs the router's route meta) so the phone app (apps/phone) can use them too.
 */

export type Role = 'owner' | 'admin' | 'operator' | 'editor' | 'viewer'

const ROLE_RANK: Record<Role, number> = { viewer: 0, editor: 1, operator: 2, admin: 3, owner: 4 }

export const ROLE_LABELS: Record<Role, string> = {
  owner: '所有者',
  admin: '管理员',
  operator: '运营',
  editor: '编辑',
  viewer: '只读',
}

/**
 * Platform roles are about the installation, not a workspace: platform admins manage users,
 * sign-up links and what each workspace may use; super admins also change registration and the
 * defaults, and appoint admins. Neither gives access to a workspace's content.
 */
export type PlatformRole = Schemas['PlatformRole']

const PLATFORM_RANK: Record<PlatformRole, number> = { user: 0, admin: 1, superadmin: 2 }

export const PLATFORM_ROLE_LABELS: Record<PlatformRole, string> = {
  superadmin: '超级管理员',
  admin: '平台管理员',
  user: '用户',
}

/** Whether `role` is at least the platform role `min` (no `min`: everyone). */
export function platformAtLeast(role: string | null | undefined, min: PlatformRole | undefined): boolean {
  if (!min) return true
  return role != null && role in PLATFORM_RANK && PLATFORM_RANK[role as PlatformRole] >= PLATFORM_RANK[min]
}

/** Whether `role` is at least `min` (no `min`: everyone). Operators can do all an editor can. */
export function atLeast(role: string | null | undefined, min: Role | undefined): boolean {
  if (!min) return true
  return role != null && role in ROLE_RANK && ROLE_RANK[role as Role] >= ROLE_RANK[min]
}
