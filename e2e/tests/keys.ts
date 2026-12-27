import { randomBytes } from 'node:crypto'

import { expect } from '@playwright/test'

import { AI_URL, PROXY_PORT, HOST } from '../stand-ins'
import type { AiService, KeyPlan } from '../stand-ins/ai-service'
import type { Exit, ProxyProvider } from '../stand-ins/proxy'
import type { Person } from './support'

/** A key the stand-in AI service accepts, with a name of its own so that tests do not meet. */
export function newKey(ai: AiService, plan: KeyPlan): string {
  return ai.key(`sk-e2e-${randomBytes(8).toString('hex')}`, plan)
}

export interface Account {
  id: string
  name: string
  status: string
  pool_id: string | null
}

/** An API key account of the stand-in service, added through the API, once the gateway knows its models. */
export async function addKeyAccount(person: Person, name: string, key: string, more: Record<string, unknown> = {}): Promise<Account> {
  const ws = `/workspaces/${person.workspace}`
  const account = await person.api.post<Account>(`${ws}/accounts`, { provider: 'custom', name, base_url: AI_URL, api_key: key, ...more })
  const known = async () => (await person.api.get<{ order: { account_id: string }[] }[]>(`${ws}/gateway/models`)).some((m) => m.order.some((step) => step.account_id === account.id))
  await expect.poll(known, { timeout: 20_000, message: `the models of ${name}` }).toBe(true)
  return account
}

export const EXITS = {
  losAngeles: { ip: '203.0.113.10', city: 'Los Angeles', country: 'US', org: 'AS64500 Stand-in Fiber', timezone: 'America/Los_Angeles' },
  tokyo: { ip: '198.51.100.20', city: 'Tokyo', country: 'JP', org: 'AS64501 Stand-in Hikari', timezone: 'Asia/Tokyo' },
} satisfies Record<string, Exit>

/** A user of the stand-in proxy provider, and the address to paste into ThingPrism. */
export function newProxyUser(proxy: ProxyProvider, exit: Exit) {
  const user = `user-${randomBytes(4).toString('hex')}`
  const password = randomBytes(8).toString('hex')
  proxy.user(user, password, exit)
  return { user, password, address: `http://${user}:${password}@${HOST}:${PROXY_PORT}` }
}

/** An application connected to the person's gateway from another machine. Returns its key. */
export async function newApp(person: Person, name: string, more: Record<string, unknown> = {}): Promise<string> {
  await person.api.call('PUT', `/workspaces/${person.workspace}/gateway`, { enabled: true, scope: 'server' })
  return (await person.api.post<{ key: string }>(`/workspaces/${person.workspace}/gateway/apps`, { name, ...more })).key
}
