import type { Pool } from '@/features/pools/api'
import { gatewayClients } from '@/providers/registry'

import type { Gateway, GatewayApp } from './api'

/** An application that can be connected. Most take an address and a key; some want a piece of text. */
export interface Client {
  id: string
  name: string
  icon: string
  /** The text for its configuration file. */
  config?: (address: string, key: string) => string
  /** The file it goes into. */
  file?: string
  /** A model name it insists on, which needs an alias here. */
  alias?: string
}

const PLAIN: readonly Client[] = [
  { id: 'cherrystudio', name: 'Cherry Studio', icon: 'cherrystudio' },
  { id: 'openwebui', name: 'Open WebUI', icon: 'openwebui' },
  { id: 'cline', name: 'Cline', icon: 'cline' },
  { id: 'roocode', name: 'Roo Code', icon: 'roocode' },
  { id: 'dify', name: 'Dify', icon: 'dify' },
  { id: 'n8n', name: 'n8n', icon: 'n8n' },
  { id: 'lobehub', name: 'LobeHub', icon: 'lobehub' },
]

/** Anything else that speaks the same language; its name is a word, not a brand. */
export const OTHER: Client = { id: 'other', name: '', icon: 'gate' }

export const CLIENTS: readonly Client[] = [...PLAIN, ...gatewayClients(), OTHER]

/** The address for whoever may connect; this computer's where the wider one is not known. */
export function baseAddress({ scope, addresses }: Pick<Gateway, 'scope' | 'addresses'>, page = globalThis.location.origin): string {
  if (scope === 'server') return addresses.server ?? addresses.local
  // A server in a container does not know its address in the network; the page was opened at it.
  if (scope === 'lan') return addresses.lan ?? (isHere(page) ? addresses.local : page)
  return addresses.local
}
const isHere = (origin: string) => /^https?:\/\/(localhost|127\.|\[::1\]|tauri\.)/.test(origin)
export const modelAddress = (gateway: Pick<Gateway, 'scope' | 'addresses'>) => `${baseAddress(gateway)}/v1`
export const mcpAddress = (gateway: Pick<Gateway, 'scope' | 'addresses'>) => `${baseAddress(gateway)}/mcp`

/** Ready-to-run curl snippet so developers can test a newly created gateway key in one paste. */
export function curlSnippet(address: string, key: string, model?: string): string {
  if (!model) return `curl -sS ${address}/models \\\n  -H "Authorization: Bearer ${key}"`
  const payload = JSON.stringify({ model, messages: [{ role: 'user', content: 'hi' }] })
  return `curl -sS ${address}/chat/completions \\\n  -H "Authorization: Bearer ${key}" \\\n  -H "Content-Type: application/json" \\\n  -d '${payload}'`
}

/** Whether nothing here answers to the names it insists on (`claude-*`), be it a model or an alias. */
export function lacksAlias({ alias }: Pick<Client, 'alias'>, models: readonly { name: string }[]): boolean {
  const stem = alias?.replace(/\*$/, '')
  return !!stem && !models.some((m) => m.name.startsWith(stem))
}

/** 「Dify」, then 「Dify 2」: applications are told apart by their names. */
export function freeName(name: string, apps: readonly Pick<GatewayApp, 'name'>[]): string {
  const taken = new Set(apps.map((a) => a.name))
  let n = 1
  while (taken.has(n === 1 ? name : `${name} ${n}`)) n += 1
  return n === 1 ? name : `${name} ${n}`
}

/**
 * The pool a new application is connected to: the first that somebody is in, for with an empty one nothing would
 * answer it. `manages`: every key of the workspace is theirs to give, which is what no pool means.
 */
export function poolFor<P extends Pick<Pool, 'use' | 'members'>>(pools: readonly P[], manages: boolean): P | undefined {
  const all = pools.filter((pool) => pool.use === 'gateway')
  return all.find((pool) => pool.members.length) ?? (manages ? undefined : all[0])
}

const MILLION = 1_000_000
/** The monthly limit is typed in millions of tokens; empty is none. */
export const limitToText = (tokens: number | null | undefined) => (tokens ? String(tokens / MILLION) : '')
export function limitFromText(text: string): number | null | undefined {
  if (!text.trim()) return null
  const millions = Number(text.replace(',', '.'))
  return Number.isFinite(millions) && millions > 0 ? Math.round(millions * MILLION) : undefined
}
