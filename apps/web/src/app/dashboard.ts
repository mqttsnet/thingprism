import type { Component } from 'vue'
import type { RouteLocationRaw } from 'vue-router'

import type { Role } from './navigation'

/**
 * The 工作台 (home) page is assembled from what features offer in `src/features/<name>/dashboard.ts`:
 *
 * - `stats`: a number with a link (作品 12 → 作品), in the overview row;
 * - `steps`: the 开始使用 checklist, shown until every step is done or the member hides it;
 * - `panels`: a card with its own component (继续编辑, 待处理…).
 *
 * A new product area adds its own file; the home page does not change.
 */
export interface DashboardStat {
  id: string
  label: string
  icon: Component
  /** Colour family of the badge: one of the theme's soft tones. */
  tone?: 'primary' | 'secondary' | 'success' | 'warning' | 'info'
  order?: number
  minRole?: Role
  fetch: (workspaceId: string) => Promise<number>
  to: (workspaceId: string) => RouteLocationRaw
}

export interface SetupStep {
  id: string
  label: string
  hint: string
  order?: number
  /** Who can complete the step; others see it with `waitingHint`. */
  doneBy?: Role
  waitingHint?: string
  check: (workspaceId: string) => Promise<boolean>
  action: { label: string; command?: string; to?: (workspaceId: string) => RouteLocationRaw }
}

export interface DashboardPanel {
  id: string
  title: string
  order?: number
  minRole?: Role
  /** `wide` panels take two thirds of the row on large screens. */
  wide?: boolean
  component: Component
}

interface DashboardModule {
  stats?: DashboardStat[]
  steps?: SetupStep[]
  panels?: DashboardPanel[]
}

const modules = Object.values(
  import.meta.glob<DashboardModule>('../features/*/dashboard.ts', { eager: true }),
)

const byOrder = (a: { order?: number }, b: { order?: number }) => (a.order ?? 99) - (b.order ?? 99)

export const dashboardStats = modules.flatMap((m) => m.stats ?? []).sort(byOrder)
export const setupSteps = modules.flatMap((m) => m.steps ?? []).sort(byOrder)
export const dashboardPanels = modules.flatMap((m) => m.panels ?? []).sort(byOrder)
