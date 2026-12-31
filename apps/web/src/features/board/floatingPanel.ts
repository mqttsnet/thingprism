import { DEFAULTS, newItem, type Choices } from './choices'
import type { BoardItem, BoardKind } from './content'
import type { Place } from './place'
import { EDGE } from './surface/useGlide'

/**
 * Up to 0.1.1 a strip with a few numbers floated on our page (总览 → 自定义). Whoever had it on gets a board with the
 * same figures, at the same corner of the page.
 */
const KEYS = {
  on: 'thingprism.floating-metrics-enabled',
  folded: 'thingprism.floating-metrics-collapsed',
  corner: 'thingprism.floating-metrics-corner',
  figures: 'thingprism.floating-metrics',
} as const

const KINDS: Record<string, BoardKind> = { usable: 'many', pools: 'pool', tokens: 'tokens', proxies: 'proxy', requests: 'gate' }
const USUAL = 'usable,pools,tokens'

function read(key: string): unknown {
  try {
    return JSON.parse(globalThis.localStorage?.getItem(key) ?? 'null')
  } catch {
    return null
  }
}

export interface Kept {
  choices: Choices
  place: Place
}

/** What becomes of the strip; null when it was not on. What was kept of it is forgotten, so this happens once. */
export function takeOverFloatingPanel(): Kept | null {
  const { on, folded, corner, figures } = { on: read(KEYS.on), folded: read(KEYS.folded), corner: read(KEYS.corner), figures: read(KEYS.figures) }
  try {
    for (const key of Object.values(KEYS)) globalThis.localStorage?.removeItem(key)
  } catch {
    // Blocked storage: nothing was read from it either.
  }
  if (on !== true) return null

  const kindsOf = (list: string) => [...new Set(list.split(',').flatMap((figure) => KINDS[figure.trim()] ?? []))]
  const chosen = kindsOf(typeof figures === 'string' ? figures : USUAL)
  const kinds = chosen.length ? chosen : kindsOf(USUAL)
  const items = kinds.map((kind, i): BoardItem => newItem(String(i + 1), kind))
  const at = typeof corner === 'string' ? corner : 'br'
  return {
    choices: { ...DEFAULTS, look: { ...DEFAULTS.look, on: true, shape: folded === true ? 'pill' : 'board', items } },
    place: { x: at.endsWith('l') ? 'left' : 'right', y: at.startsWith('t') ? 'top' : 'bottom', dx: EDGE, dy: EDGE },
  }
}
