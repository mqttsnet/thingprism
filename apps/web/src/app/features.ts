import type { RouteRecordRaw } from 'vue-router'

/**
 * Each feature (src/features/<name>/routes.ts) default-exports its routes, which are mounted
 * under /w/:workspaceId. Routes with `meta.nav` appear in the side navigation, under
 * `meta.navGroup` and with `meta.navIcon` when set.
 */
const modules = import.meta.glob<{ default: RouteRecordRaw[] }>('../features/*/routes.ts', { eager: true })

export const featureRoutes: RouteRecordRaw[] = Object.values(modules).flatMap((module) => module.default)
