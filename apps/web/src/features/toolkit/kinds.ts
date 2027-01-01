import type { Provider } from '@/features/accounts/vendors'
import { hasText, t } from '@/shared/i18n/text'
import type { Tone } from '@/shared/ui/StatusDot.vue'

import type { Kind, ToolkitItem } from './api'

declare module '@/shared/ui/card/types' {
  interface CardKinds {
    skill: ToolkitItem
  }
}

/** The three kinds of things given to tools, and what a tool must be able to take for each. */
export const KINDS: readonly Kind[] = ['skill', 'mcp', 'rule']
const NEEDS: Record<Kind, string> = { skill: 'skills', mcp: 'mcp', rule: 'rules' }

/** More tools than this do not fit beside the list. */
const MOST_COLUMNS = 7

/** Tools that can take a kind: those somebody uses or has something in first, in their usual order. */
export function toolsFor(kind: Kind, providers: readonly Provider[], items: readonly ToolkitItem[], used: ReadonlySet<string>): Provider[] {
  const able = providers.filter((p) => p.supports.includes(NEEDS[kind]))
  const known = able.filter((p) => used.has(p.id) || items.some((i) => i.enabled_for.includes(p.id)))
  return (known.length ? known : able).slice(0, MOST_COLUMNS)
}

/** What a server says each conversation costs before anything is said. */
export const costOf = (items: readonly ToolkitItem[]) =>
  items.filter((i) => i.enabled_for.length && i.status !== 'needs_login').reduce((sum, i) => sum + (i.tokens ?? 0), 0)

export const TONES: Record<ToolkitItem['status'], Tone> = { ok: 'ok', needs_login: 'warn', failed: 'warn', differs: 'warn' }

/** Whether somebody else's program owns it: it can be switched here, not changed or removed. */
export const isOwned = (item: Pick<ToolkitItem, 'builtin' | 'managed_by'>) => item.builtin || item.managed_by !== null

/** What the workspace offers is changed by those who may do that; what is on a computer, by who works there. */
export interface Rights {
  edit: boolean
  share: boolean
}
export const mayChange = (item: Pick<ToolkitItem, 'on_device'>, rights: Rights) => (item.on_device ? rights.edit : rights.share)
/** One sign-in serves everybody who uses the entry, so it is not every member's to make or end. */
export const maySignIn = (item: Pick<ToolkitItem, 'on_device' | 'public'>, rights: Rights) =>
  item.on_device && !item.public ? rights.edit : rights.share

/** Where something comes from: words of ours are translated, names of programs are not. */
export function originText(origin: ToolkitItem['source']): string {
  const key = `toolkit.origin.${origin.code}`
  return hasText(key) ? t(key) : origin.text
}

export function iconOf(item: Pick<ToolkitItem, 'kind' | 'source'>): string {
  if (item.kind === 'rule') return 'file'
  if (item.kind === 'skill') return 'star'
  return item.source.code === 'github' ? 'github' : 'mcp'
}
