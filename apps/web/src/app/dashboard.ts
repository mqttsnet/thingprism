import type { Component } from 'vue'
import type { RouteLocationRaw } from 'vue-router'

import type { Role } from './navigation'
import { fromModules, type Feature } from './workspaceFeatures'

/**
 * The 工作台 (home) page is assembled from what features offer in `src/features/<name>/dashboard.ts`:
 *
 * - `attention`: what a member should act on now (账号需要登录, 发布待确认…), in the 需要处理 card;
 * - `stats`: a number with a link (作品 12 → 作品), in the overview row;
 * - `steps`: the 开始使用 checklist, shown until every step is done or the member hides it;
 * - `panels`: a card with its own component (继续编辑, 接下来的发布…).
 *
 * A new product area adds its own file; the home page does not change. Each item carries the
 * `feature` of its folder (./workspaceFeatures.ts) and is left out where that feature is off.
 */

/** A number, with an optional second line and the last few days for a small trend line. */
export interface StatValue {
  value: number
  hint?: string
  /** Oldest first, e.g. one value per day. */
  trend?: number[]
}

export interface DashboardStat {
  id: string
  label: string
  icon: Component
  /** Colour family of the badge: one of the theme's soft tones. */
  tone?: 'primary' | 'secondary' | 'success' | 'warning' | 'info'
  order?: number
  minRole?: Role
  feature?: Feature
  fetch: (workspaceId: string) => Promise<number | StatValue>
  to: (workspaceId: string) => RouteLocationRaw
}

/** One line of 需要处理: a count of things in one state, linking to the list that shows them. */
export interface AttentionItem {
  id: string
  /** The whole line, count included: 「2 个账号需要登录」. */
  label: string
  hint?: string
  count: number
  /** `error`: something stopped; `warning`: waits for a person; `info`: worth a look. */
  tone: 'error' | 'warning' | 'info'
  action: string
  to: RouteLocationRaw
}

export interface AttentionSource {
  id: string
  order?: number
  minRole?: Role
  feature?: Feature
  /** Only the lines with something to do; an empty list when all is well. */
  fetch: (workspaceId: string) => Promise<AttentionItem[]>
}

export interface SetupStep {
  id: string
  label: string
  hint: string
  order?: number
  /** Who can complete the step; others see it with `waitingHint`. */
  doneBy?: Role
  feature?: Feature
  waitingHint?: string
  check: (workspaceId: string) => Promise<boolean>
  action: { label: string; command?: string; to?: (workspaceId: string) => RouteLocationRaw }
}

export interface DashboardPanel {
  id: string
  title: string
  order?: number
  minRole?: Role
  feature?: Feature
  /** `wide` panels take two thirds of the row on large screens. */
  wide?: boolean
  component: Component
}

interface DashboardModule {
  attention?: AttentionSource[]
  stats?: DashboardStat[]
  steps?: SetupStep[]
  panels?: DashboardPanel[]
}

const modules = import.meta.glob<DashboardModule>('../features/*/dashboard.ts', { eager: true })

const byOrder = (a: { order?: number }, b: { order?: number }) => (a.order ?? 99) - (b.order ?? 99)

export const attentionSources = fromModules(modules, (m) => m.attention).sort(byOrder)
export const dashboardStats = fromModules(modules, (m) => m.stats).sort(byOrder)
export const setupSteps = fromModules(modules, (m) => m.steps).sort(byOrder)
export const dashboardPanels = fromModules(modules, (m) => m.panels).sort(byOrder)

export function statValue(value: number | StatValue | undefined): StatValue | undefined {
  return typeof value === 'number' ? { value } : value
}

/** How many things need a hand, for the line under the greeting. */
export function attentionSummary(items: AttentionItem[]): string {
  if (!items.length) return '一切正常，今天想做点什么？'
  const urgent = items.filter((i) => i.tone !== 'info').length
  return urgent ? `有 ${urgent} 件事需要你处理` : `有 ${items.length} 件事值得看一眼`
}
