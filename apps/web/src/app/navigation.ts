import type { Ref } from 'vue'
import type { RouteRecordNormalized } from 'vue-router'

import type { Schemas } from '@/shared/api/client'

import { enabled } from './workspaceFeatures'

/**
 * Navigation is data: each page says in its own `routes.ts` where it belongs,
 *
 *   meta: { nav: { place: 'main', label: 'nav.accounts', icon: 'users', order: 20 } }
 *   meta: { settings: { group: 'app', label: 'notifications.title', icon: 'bell', order: 20 } }
 *
 * Labels are message keys. `main` is the upper part of the rail (daily work), `lower` its foot. Pages of a feature the
 * workspace has not been given (./workspaceFeatures.ts) are left out.
 */
export type Role = Schemas['Role']

const ROLE_RANK: Record<Role, number> = { viewer: 0, member: 1, admin: 2, owner: 3 }

/**
 * Platform roles are about the installation, not a workspace: platform admins manage users,
 * sign-up links and what each workspace may use; super admins also change registration and the
 * defaults, and appoint admins. Neither gives access to a workspace's content.
 */
export type PlatformRole = Schemas['PlatformRole']

const PLATFORM_RANK: Record<PlatformRole, number> = { user: 0, admin: 1, superadmin: 2 }

/** Whether `role` is at least the platform role `min` (no `min`: everyone). */
export function platformAtLeast(role: string | null | undefined, min: PlatformRole | undefined): boolean {
  if (!min) return true
  return role != null && role in PLATFORM_RANK && PLATFORM_RANK[role as PlatformRole] >= PLATFORM_RANK[min]
}

/** Whether `role` is at least `min` (no `min`: everyone). */
export function atLeast(role: string | null | undefined, min: Role | undefined): boolean {
  if (!min) return true
  return role != null && role in ROLE_RANK && ROLE_RANK[role as Role] >= ROLE_RANK[min]
}

/** Health status bubbled up from a page to its rail icon (red for failures, amber for warnings). */
export interface RailStatus {
  tone: 'error' | 'warn'
  count?: number
  label?: string
}

/** A page's place in the rail (`meta.nav`). */
export interface NavEntry {
  place: 'main' | 'lower'
  label: string
  icon: string
  order: number
  minRole?: Role
  /** Number on the icon: things on that page waiting for the user. Called while the rail is set up. */
  badge?: (workspaceId: Readonly<Ref<string>>) => Readonly<Ref<number>>
  /** A semantic health dot (error/warn) bubbled up to the rail when no numeric badge is shown. */
  status?: (workspaceId: Readonly<Ref<string>>) => Readonly<Ref<RailStatus | null>>
  /** A dot on the icon: something new there that does not wait for an answer. */
  notice?: () => Readonly<Ref<boolean>>
}

/**
 * Parts of the settings menu, in order: how the app behaves, the pages that are too rarely used for
 * the rail, administration, and what this is. `me` is not in the menu: it opens from the avatar.
 */
export type SettingsGroup = 'app' | 'pages' | 'platform' | 'about' | 'me'

export const SETTINGS_GROUPS: readonly { key: SettingsGroup; label: string }[] = [
  { key: 'app', label: '' },
  { key: 'pages', label: '' },
  { key: 'platform', label: '' },
  { key: 'about', label: '' },
  { key: 'me', label: 'me.title' },
]

/** A page's place in the settings (`meta.settings`). */
export interface SettingsEntry {
  group: SettingsGroup
  label: string
  icon: string
  order: number
  minRole?: Role
  /**
   * Installation-wide administration: listed for this platform role and above, whatever the workspace
   * role. Together with `minRole` one of the two is enough.
   */
  platformRole?: Exclude<PlatformRole, 'user'>
  /** The page brings its own heading (with buttons beside it); others get their label as one. */
  ownHeading?: boolean
  /** A dot beside the name, as in the rail. */
  notice?: () => Readonly<Ref<boolean>>
  /** Left out of the menu where this device has no use for it. */
  when?: () => boolean
}

export interface NavPage extends NavEntry {
  key: string
}

export interface SettingsPage extends SettingsEntry {
  key: string
}

const byOrder = (a: { order: number }, b: { order: number }) => a.order - b.order

/** Pages of the rail that `role` may open in a workspace with `features` (omitted: all), in order. */
export function navPages(
  records: readonly RouteRecordNormalized[],
  role: string | null | undefined,
  features?: readonly string[],
): NavPage[] {
  return records
    .filter((r) => r.meta.nav && r.name && enabled(r.meta.feature, features))
    .map((r) => ({ key: String(r.name), ...r.meta.nav! }))
    .filter((page) => atLeast(role, page.minRole))
    .sort(byOrder)
}

/** Settings pages, grouped and in order; groups without pages are left out. */
export function settingsGroups(
  records: readonly RouteRecordNormalized[],
  role: string | null | undefined,
  platformRole?: string | null,
  features?: readonly string[],
): { key: SettingsGroup; label: string; pages: SettingsPage[] }[] {
  const pages = records
    .filter((r) => r.meta.settings && r.name && enabled(r.meta.feature, features))
    .map((r) => ({ key: String(r.name), ...r.meta.settings! }))
    .filter(({ minRole, platformRole: platform, when }) => {
      if (when && !when()) return false
      const [here, everywhere] = [atLeast(role, minRole), platformAtLeast(platformRole, platform)]
      return minRole && platform ? here || everywhere : here && everywhere
    })
    .sort(byOrder)
  return SETTINGS_GROUPS.map((group) => ({ ...group, pages: pages.filter((p) => p.group === group.key) })).filter(
    (group) => group.pages.length > 0,
  )
}

/** Label of a route for the window title: its own title, or its place in the navigation. */
export function pageLabel(record: { meta: { nav?: NavEntry; settings?: SettingsEntry; title?: string } }): string | undefined {
  return record.meta.title ?? record.meta.settings?.label ?? record.meta.nav?.label
}
