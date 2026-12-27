import type { Component } from 'vue'

import type { Vendor } from './vendor'

/** Finds what a vendor adds to the web; see ./vendor.ts for what that can be. */
const modules = import.meta.glob<{ default: Vendor }>('./*/index.ts', { eager: true })

const VENDORS: ReadonlyMap<string, Vendor> = new Map(Object.values(modules).map((m) => [m.default.id, m.default]))

const NOTHING: Vendor = { id: '' }

/** What the web adds for `provider`; an empty record for a vendor without a folder. */
export function vendor(provider: string | null | undefined): Vendor {
  return (provider && VENDORS.get(provider)) || NOTHING
}

/** Programs with a configuration of their own for the gateway. */
export function gatewayClients() {
  return [...VENDORS.values()].flatMap(({ id, gateway }) => (gateway ? [{ id, ...gateway }] : []))
}

/** The panels of a vendor among the ids the server says apply. */
export function vendorPanels(provider: string, ids: readonly string[]): Component[] {
  const own = vendor(provider).panels ?? {}
  return ids.flatMap((id) => (own[id] ? [own[id]] : []))
}
