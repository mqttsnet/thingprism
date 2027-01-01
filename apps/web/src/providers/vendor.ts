import type { Component } from 'vue'

import type { Schemas } from '@/shared/api/client'

/**
 * What the web shows for one provider only. Everything general comes from the server (its name, logo,
 * ways to sign in, what it supports), so most need no folder here. One that needs its own words or
 * its own panel gets `src/providers/<id>/index.ts`, with its texts in `messages.ts` beside it:
 *
 *   export default defineVendor({ id: 'some-id', signInHints: { device_code: 'some-id.hint' } })
 *
 * Folders never import from each other, and nothing outside this directory names one: pages ask the
 * registry and render what it returns. ./registry.test.ts checks both. Texts are message keys.
 */
export type LoginMethod = Schemas['SignInCreate']['method']
export type QuotaKind = Schemas['QuotaWindow']['kind']

/** Props every panel receives. */
export interface PanelProps {
  account: Schemas['AccountOut']
}

export interface Vendor {
  id: string
  /** A sentence under a way to sign in that needs one. */
  signInHints?: Partial<Record<LoginMethod, string>>
  /** What to paste back after signing in through a copied link, when it is not the address. */
  paste?: { question: string; placeholder: string }
  /** Other names people look for it by: what it was called before, or what a part of it is called. */
  alsoCalled?: readonly string[]
  /** The official page that says how its program is installed. */
  installGuide?: string
  /** The official page where a reset of the quota is used, which the vendor gives now and then. */
  resetPage?: string
  /** Its own words for a quota window. */
  quotaLabels?: Partial<Record<QuotaKind, { short: string; long: string }>>
  /** What is different while its program on a computer uses a key or the gateway. */
  switchNote?: string
  /** Whose models it works with by itself, where that is not the vendor it is listed under (`GatewayModel.maker`). */
  maker?: string
  /** What to know before several windows of its desktop app are open. */
  desktopNote?: string
  /** How its program is pointed at our gateway, when it takes more than an address and a key. */
  gateway?: {
    name: string
    icon: string
    config: (address: string, key: string) => string
    /** The settings file that text goes into, where the text does not say it itself. */
    file?: string
    /** A model name it insists on: the gateway needs an alias for it. */
    alias?: string
  }
  /** Panels by the ids in `ProviderOut.panels`. */
  panels?: Record<string, Component>
}

export const defineVendor = (vendor: Vendor): Vendor => vendor
