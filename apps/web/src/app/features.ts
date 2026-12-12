import type { RouteRecordRaw } from 'vue-router'

import { featureOfPath, type Feature } from './workspaceFeatures'

/**
 * Each feature (src/features/<name>/routes.ts) default-exports its routes. Routes with
 * `meta.settings` are settings pages: they are mounted under /w/:workspaceId/settings/ inside the
 * settings layout. Routes with `meta.open` (pages reached from a link, such as an invitation) are
 * mounted at the root, outside any workspace. All others are mounted under /w/:workspaceId. See
 * ./navigation.ts for how `meta.nav` and `meta.settings` place a page in the navigation.
 *
 * Every route is stamped with `meta.feature`, the workspace feature of its folder
 * (./workspaceFeatures.ts): the navigation leaves it out and the router refuses it in a workspace
 * that has not been given that feature.
 */
const modules = import.meta.glob<{ default: RouteRecordRaw[] }>('../features/*/routes.ts', { eager: true })

function stamp(route: RouteRecordRaw, feature: Feature | undefined): RouteRecordRaw {
  if (!feature) return route
  const children = route.children?.map((child) => stamp(child, feature))
  return { ...route, meta: { feature, ...route.meta }, ...(children ? { children } : {}) } as RouteRecordRaw
}

const all: RouteRecordRaw[] = Object.entries(modules).flatMap(([path, module]) =>
  module.default.map((route) => stamp(route, featureOfPath(path))),
)

export const featureRoutes = all.filter((route) => !route.meta?.settings && !route.meta?.open)
export const settingsRoutes = all.filter((route) => route.meta?.settings)
export const openRoutes = all.filter((route) => route.meta?.open)
