import type { RouteLocationRaw } from 'vue-router'

import { fromModules, type Feature } from './workspaceFeatures'

/**
 * What ⌘K finds. Each feature offers its own records from `src/features/<name>/search.ts` (default
 * export: `SearchProvider`), picked up automatically; pages of the rail are always among them.
 */
export interface SearchHit {
  id: string
  label: string
  /** What kind of thing it is, shown at the right. */
  kind: string
  icon?: string | null
  country?: string
  /** Words it is also found by. */
  words?: readonly string[]
  to?: RouteLocationRaw
  /** Instant command action instead of navigation. */
  run?: () => void
}

export interface SearchProvider {
  order: number
  /** Everything the feature has in a workspace; it is filtered here. */
  load: (workspaceId: string) => Promise<SearchHit[]>
  /** Set from the folder the provider comes from. */
  feature?: Feature
}

const modules = import.meta.glob<{ default: SearchProvider }>('../features/*/search.ts', { eager: true })

export const searchProviders: SearchProvider[] = fromModules(modules, (m) => [m.default]).sort((a, b) => a.order - b.order)

/** Whether every word of `query` is somewhere in the hit. */
export function matches(query: string, hit: Pick<SearchHit, 'label' | 'kind' | 'words'>): boolean {
  const haystack = [hit.label, hit.kind, ...(hit.words ?? [])].join(' ').toLowerCase()
  return query.toLowerCase().split(/\s+/).filter(Boolean).every((word) => haystack.includes(word))
}
