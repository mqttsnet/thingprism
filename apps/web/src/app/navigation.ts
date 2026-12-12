import {
  IconAdjustmentsHorizontal,
  IconBuildingCommunity,
  IconChartHistogram,
  IconFolders,
  IconLayoutDashboard,
  IconPencil,
  IconRobot,
  IconSend,
  IconServer2,
  IconUser,
  IconUserCircle,
} from '@tabler/icons-vue'
import type { Component } from 'vue'
import type { RouteRecordNormalized } from 'vue-router'

import type { Schemas } from '@/shared/api/client'

import { enabled } from './workspaceFeatures'

/**
 * Navigation is data. Sections and settings groups are declared here, once, in product order; each
 * page declares where it belongs in its own `routes.ts`:
 *
 *   meta: { nav: { section: 'content', label: '作品', order: 10, icon: IconBooks } }
 *   meta: { settings: { group: 'workspace', label: 'AI 模型', order: 10, minRole: 'admin' } }
 *
 * A section appears once it has a page the member may open; with a single page it is shown as a
 * plain entry, with several as an expandable group. Pages of a feature the workspace has not been
 * given (see ./workspaceFeatures.ts) are left out. Adding a product area means adding a section
 * here and routes in a feature folder, nothing else.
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

export interface NavSection {
  key: string
  label: string
  icon: Component
}

/** Top-level areas, in the order content moves through them: create, collect, publish, review. */
export const NAV_SECTIONS: readonly NavSection[] = [
  { key: 'home', label: '工作台', icon: IconLayoutDashboard },
  { key: 'agent', label: 'AI 任务', icon: IconRobot },
  { key: 'content', label: '内容', icon: IconPencil },
  { key: 'library', label: '素材库', icon: IconFolders },
  { key: 'publish', label: '分发', icon: IconSend },
  { key: 'accounts', label: '账号与环境', icon: IconUserCircle },
  { key: 'insights', label: '复盘', icon: IconChartHistogram },
]

export interface SettingsGroup {
  key: string
  label: string
  icon: Component
}

export const SETTINGS_GROUPS: readonly SettingsGroup[] = [
  { key: 'personal', label: '个人', icon: IconUser },
  { key: 'workspace', label: '工作区', icon: IconAdjustmentsHorizontal },
  { key: 'platform', label: '平台管理', icon: IconBuildingCommunity },
  { key: 'system', label: '系统', icon: IconServer2 },
]

/** A page's place in the side navigation (`meta.nav`). */
export interface NavEntry {
  section: string
  label: string
  order?: number
  icon?: Component
  minRole?: Role
}

/** A page's place in the settings navigation (`meta.settings`). */
export interface SettingsEntry {
  group: string
  label: string
  order?: number
  icon?: Component
  minRole?: Role
  /** Installation-wide administration: listed for this platform role and above, whatever the workspace role. */
  platformRole?: Exclude<PlatformRole, 'user'>
  /** One line under the page title. */
  description?: string
}

export interface NavPage {
  key: string
  label: string
  icon?: Component
  /** Key of the section (or settings group) the page is listed under. */
  section: string
}

export interface NavTreeSection extends NavSection {
  pages: NavPage[]
}

function byOrder<T extends { order?: number }>(a: T, b: T): number {
  return (a.order ?? 99) - (b.order ?? 99)
}

/**
 * Sections with the pages `role` may open in a workspace with `features` (omitted: all), both in
 * order; empty sections are left out. Reads the flattened route list: an empty-path child
 * normalizes to its parent's path, so walking a parent's `children` by path is unreliable.
 */
export function navTree(
  records: RouteRecordNormalized[],
  role: string | null | undefined,
  features?: readonly string[],
): NavTreeSection[] {
  const entries = records
    .filter((r) => r.meta.nav && r.name && enabled(r.meta.feature, features))
    .map((r) => ({ name: String(r.name), ...r.meta.nav! }))
  for (const entry of entries) {
    if (!NAV_SECTIONS.some((s) => s.key === entry.section)) {
      throw new Error(`Route "${entry.name}" names an unknown navigation section "${entry.section}"`)
    }
  }
  return NAV_SECTIONS.map((section) => ({
    ...section,
    pages: entries
      .filter((e) => e.section === section.key && atLeast(role, e.minRole))
      .sort(byOrder)
      .map((e) => ({ key: e.name, label: e.label, icon: e.icon, section: section.key })),
  })).filter((section) => section.pages.length > 0)
}

export interface SettingsTreeGroup extends SettingsGroup {
  pages: (NavPage & { description?: string })[]
}

/**
 * Settings pages a member with `role` in the workspace and `platformRole` on the installation may
 * open in a workspace with `features` (omitted: all), grouped and in order.
 */
export function settingsTree(
  records: RouteRecordNormalized[],
  role: string | null | undefined,
  platformRole?: string | null,
  features?: readonly string[],
): SettingsTreeGroup[] {
  const entries = records
    .filter((r) => r.meta.settings && r.name && enabled(r.meta.feature, features))
    .map((r) => ({ name: String(r.name), ...r.meta.settings! }))
  return SETTINGS_GROUPS.map((group) => ({
    ...group,
    pages: entries
      .filter((e) => e.group === group.key && atLeast(role, e.minRole) && platformAtLeast(platformRole, e.platformRole))
      .sort(byOrder)
      .map((e) => ({ key: e.name, label: e.label, icon: e.icon, section: group.key, description: e.description })),
  })).filter((group) => group.pages.length > 0)
}

/** Label of a route for the window title and the trail: its nav or settings label. */
export function pageLabel(record: { meta: { nav?: NavEntry; settings?: SettingsEntry; title?: string } }) {
  return record.meta.title ?? record.meta.nav?.label ?? record.meta.settings?.label
}
