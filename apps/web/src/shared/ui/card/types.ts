import type { Component } from 'vue'

import type { Share } from '../StackMeter.vue'
import type { Tone } from '../StatusDot.vue'

/**
 * What a card shows, in words and numbers. Every page turns what it has into one of these; how it looks is
 * decided in one place (./card.css), and no page writes styles for it.
 */
export interface CardModel {
  id: string
  /** A logo or an icon by its name (shared/icons). Its colour comes with it (assets/icons/tints.ts). */
  icon: string
  /** Another colour than the icon's: a name from there, or `#rrggbb`. */
  tint?: string
  /** A country, whose flag takes the place of the logo. */
  flag?: string | null
  title: string
  sub?: string
  /** `sub` is an address, a path or a key. */
  code?: boolean
  badges?: CardBadge[]
  /** What is left, as a ring around the logo. Nothing: no ring, and the logo on a square. */
  ring?: CardRing | null
  /** Kept at the top, and the button that lets it go. */
  pin?: { label: string; press: () => void }
  /** On or off, at the corner. */
  toggle?: { on: boolean; label: string; change: (on: boolean) => void; disabled?: boolean }
  blocks?: (CardBlock | false | null | undefined)[]
  state?: CardState
  actions?: (CardAction | false | null | undefined)[]
  /** What the edge says: something waits, something is broken, out of use. */
  tone?: 'warn' | 'bad' | 'off'
  /** It is at work right now: its bars show that something flows. */
  live?: boolean
}

/**
 * The kinds of cards others may add to (./extend.ts), with what each is made from. A feature names its own where
 * it describes the card: `declare module '@/shared/ui/card/types' { interface CardKinds { account: Account } }`.
 */
// eslint-disable-next-line @typescript-eslint/no-empty-object-type
export interface CardKinds {}

export interface CardRing {
  /** In percent. */
  left: number
  /** Below this it warns; 20 if nothing is said. */
  low?: number
  /** What it is that is left: a ring alone says nothing to anybody. */
  label: string
}

export interface CardBadge {
  text: string
  /** `plan`: in the colour of the logo. */
  kind?: 'plain' | 'plan' | 'warn' | 'new'
  title?: string
  press?: () => void
}

export interface CardState {
  tone: Tone
  text: string
  title?: string
  /** The dot breathes. */
  live?: boolean
}

export interface CardAction {
  icon: string
  label: string
  press: () => void
  /** `main`: with its words on it. `hot`: that, and filled: the one thing to do now. */
  kind?: 'icon' | 'main' | 'hot'
  loading?: boolean
  disabled?: boolean
}

export interface CardMeter {
  key: string
  label: string
  /** 0 to 100; null is unknown and drawn as such. */
  value: number | null
  /** In place of the percentage. */
  text?: string
  /** Under the bar. */
  note?: string
  /** When it is full again: counted down under the bar. */
  until?: string | null
  /** Where it would be, were it used evenly. */
  pace?: number | null
  /** Below this it counts as little. */
  low?: number
  /** An old reading. */
  stale?: boolean
  title?: string
}

export interface CardFact {
  icon?: string
  flag?: string | null
  text: string
  /** In grey behind it. */
  more?: string
  warn?: boolean
  title?: string
}

export interface CardLogo {
  key: string
  icon: string
  label: string
}

/**
 * The parts a card is put together from. What only one page has: `custom` shows a component of its own, and
 * `slot` what the page writes into its slot `block-<name>`.
 */
export type CardBlock =
  | { type: 'meters'; items: CardMeter[] }
  | { type: 'figure'; label: string; value: string; unit?: string; title?: string; trend?: readonly number[]; trendKind?: 'amount' | 'checks'; warn?: boolean }
  | { type: 'facts'; items: (CardFact | false | null | undefined)[] }
  | { type: 'logos'; items: CardLogo[]; text?: string; shown?: number }
  | { type: 'shares'; items: readonly Share[]; label: string; /** What they have together, in percent. */ total?: { label: string; left: number } }
  | { type: 'note'; text: string; bad?: boolean; title?: string }
  | { type: 'words'; text: string }
  | { type: 'custom'; component: Component; props?: Record<string, unknown> }
  | { type: 'slot'; name: string }

export type CardBlockOf<T extends CardBlock['type']> = Extract<CardBlock, { type: T }>

export const meters = (...items: CardMeter[]): CardBlock => ({ type: 'meters', items })
export const facts = (...items: (CardFact | false | null | undefined)[]): CardBlock | null => (items.some(Boolean) ? { type: 'facts', items } : null)
