import { ACCENTS, TONES } from '../theme'

/**
 * What people may change about the looks (设置 → 外观). Kept per device in one versioned record; the
 * order of each list is the order on the page, the first value is not always the default.
 */
export const LOOK_OPTIONS = {
  theme: ['light', 'dark', 'auto'],
  accent: Object.keys(ACCENTS) as (keyof typeof ACCENTS)[],
  tone: Object.keys(TONES) as (keyof typeof TONES)[],
  rail: ['std', 'wide', 'slim'],
  density: ['cozy', 'tight'],
  corners: ['round', 'mid', 'square'],
  size: [90, 100, 110],
  quotaBar: [true, false],
  glass: [true, false],
  motion: ['auto', 'less'],
} as const

export type Look = { [K in keyof typeof LOOK_OPTIONS]: (typeof LOOK_OPTIONS)[K][number] }

export const DEFAULT_LOOK: Look = {
  theme: 'auto',
  accent: 'coral',
  tone: 'prism',
  rail: 'std',
  density: 'cozy',
  corners: 'round',
  size: 100,
  quotaBar: true,
  glass: true,
  motion: 'auto',
}

export const LOOK_KEY = 'thingprism.look'
/** Goes up when the meaning of a value changes; new options need no new version. */
const VERSION = 1

/** The saved choices; anything unknown or missing is the default. */
export function parseLook(saved: string | null | undefined): Look {
  let record: Record<string, unknown> = {}
  try {
    const value: unknown = JSON.parse(saved ?? '')
    if (value && typeof value === 'object' && (value as { v?: unknown }).v === VERSION) record = value as Record<string, unknown>
  } catch {
    // Nothing saved, or not readable: the defaults.
  }
  const known = Object.entries(LOOK_OPTIONS).filter(([key, values]) => (values as readonly unknown[]).includes(record[key]))
  return { ...DEFAULT_LOOK, ...Object.fromEntries(known.map(([key]) => [key, record[key]])) }
}

export const writeLook = (look: Look): string => JSON.stringify({ v: VERSION, ...look })

export const isDefaultLook = (look: Look): boolean =>
  (Object.keys(DEFAULT_LOOK) as (keyof Look)[]).every((key) => look[key] === DEFAULT_LOOK[key])

/** How round corners are, as a part of what they are at their roundest. */
export const CORNER_SCALE: Record<Look['corners'], number> = { round: 1, mid: 0.6, square: 0.25 }
