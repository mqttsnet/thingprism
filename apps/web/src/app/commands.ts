import type { Component } from 'vue'
import type { RouteLocationRaw, Router } from 'vue-router'

import type { Role } from './navigation'
import { fromModules, type Feature } from './workspaceFeatures'

/**
 * Actions offered by the 新建 menu and the command palette (⌘K). Each feature lists its own in
 * `src/features/<name>/commands.ts` (default export: `Command[]`; named export `search`: a
 * `SearchProvider`); they are picked up automatically.
 *
 * A command either opens a route (`to`) or runs code (`run`). Pages that open a dialog from a
 * command read a query parameter (for example `?new=link` on 资料), so the same action also works
 * from a bookmark or a link. Commands and search of a feature the workspace has not been given are
 * left out (`feature` is set from the folder, see ./workspaceFeatures.ts).
 */
export interface CommandContext {
  workspaceId: string
  router: Router
  /** Ask the browser for files. Must be called synchronously from the click that ran the command. */
  pickFiles: (options: { accept?: string; multiple?: boolean }) => Promise<File[]>
}

export interface Command {
  id: string
  label: string
  /** `create` commands appear in the 新建 menu as well as in the palette. */
  group: 'create' | 'action'
  icon?: Component
  /** Extra words the palette matches, e.g. English names or synonyms. */
  keywords?: string[]
  /** One short line shown next to the label. */
  hint?: string
  minRole?: Role
  /** Set from the folder the command comes from. */
  feature?: Feature
  order?: number
  to?: (ctx: CommandContext) => RouteLocationRaw
  run?: (ctx: CommandContext) => unknown
}

/** Records a feature offers to the command palette's search (works, assets, sources…). */
export interface SearchHit {
  id: string
  label: string
  hint?: string
  to: RouteLocationRaw
}

export interface SearchProvider {
  id: string
  /** Group heading in the palette. */
  label: string
  icon?: Component
  minRole?: Role
  /** Set from the folder the provider comes from. */
  feature?: Feature
  order?: number
  search: (workspaceId: string, query: string) => Promise<SearchHit[]>
}

const modules = import.meta.glob<{ default?: Command[]; search?: SearchProvider }>('../features/*/commands.ts', {
  eager: true,
})

const byOrder = (a: { order?: number }, b: { order?: number }) => (a.order ?? 99) - (b.order ?? 99)

export const featureCommands: Command[] = fromModules(modules, (module) => module.default).sort(byOrder)

export const searchProviders: SearchProvider[] = fromModules(modules, (module) =>
  module.search ? [module.search] : [],
).sort(byOrder)

export async function runCommand(command: Command, ctx: CommandContext): Promise<void> {
  if (command.to) await ctx.router.push(command.to(ctx))
  else await command.run?.(ctx)
}

/** Case-insensitive match of every word of `query` against the label, hint and keywords. */
export function matches(query: string, ...texts: (string | undefined)[]): boolean {
  const haystack = texts.filter(Boolean).join(' ').toLowerCase()
  return query
    .toLowerCase()
    .split(/\s+/)
    .filter(Boolean)
    .every((word) => haystack.includes(word))
}
