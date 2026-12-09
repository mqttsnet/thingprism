import type { RouteRecordRaw } from 'vue-router'

/**
 * Each feature (src/features/<name>/routes.ts) default-exports its routes. Routes with
 * `meta.settings` are settings pages: they are mounted under /w/:workspaceId/settings/ inside the
 * settings layout. Routes with `meta.open` (pages reached from a link, such as an invitation) are
 * mounted at the root, outside any workspace. All others are mounted under /w/:workspaceId. See
 * ./navigation.ts for how `meta.nav` and `meta.settings` place a page in the navigation.
 */
const modules = import.meta.glob<{ default: RouteRecordRaw[] }>('../features/*/routes.ts', { eager: true })

const all: RouteRecordRaw[] = Object.values(modules).flatMap((module) => module.default)

export const featureRoutes = all.filter((route) => !route.meta?.settings && !route.meta?.open)
export const settingsRoutes = all.filter((route) => route.meta?.settings)
export const openRoutes = all.filter((route) => route.meta?.open)
