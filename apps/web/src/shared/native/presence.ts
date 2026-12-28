import { currentShell, invokeDesktop } from './platform'

/** Whether somebody is at this computer: notifications go where the person is. */

const KEY = 'thingprism.place'
const TOUCHES = ['pointerdown', 'pointermove', 'keydown', 'wheel'] as const

let own: string | undefined

/** A name for this browser or app that means nothing elsewhere. The tabs of a browser share it. */
export function placeId(): string {
  try {
    own ??= globalThis.localStorage?.getItem(KEY) ?? undefined
  } catch {
    // Private mode: a new one for every page.
  }
  if (!own) {
    own = newId()
    try {
      globalThis.localStorage?.setItem(KEY, own)
    } catch {
      // As above.
    }
  }
  return own
}

/** `crypto.randomUUID` exists only on HTTPS and localhost. */
function newId(): string {
  const bytes = crypto.getRandomValues(new Uint8Array(16))
  bytes[6] = (bytes[6]! & 0x0f) | 0x40
  bytes[8] = (bytes[8]! & 0x3f) | 0x80
  const hex = [...bytes].map((byte) => byte.toString(16).padStart(2, '0')).join('')
  return [hex.slice(0, 8), hex.slice(8, 12), hex.slice(12, 16), hex.slice(16, 20), hex.slice(20)].join('-')
}

let touchedAt = Date.now()
let watching = false
const touched = () => (touchedAt = Date.now())

function watch(): void {
  if (watching) return
  watching = true
  for (const name of TOUCHES) globalThis.addEventListener?.(name, touched, { passive: true, capture: true })
}

/**
 * Seconds since anybody touched the computer. A browser knows only of its own page; the desktop app asks
 * the system, and where that does not say (some Linux desktops) the page has to do.
 */
export async function idleSeconds(): Promise<number> {
  watch()
  const page = Math.round((Date.now() - touchedAt) / 1000)
  if (currentShell() !== 'desktop') return page
  const system = await invokeDesktop('idle_seconds').catch(() => null)
  return typeof system === 'number' ? Math.min(page, Math.round(system)) : page
}

/** Somebody is looking at this page right now. */
export const inFront = () => globalThis.document?.visibilityState === 'visible' && globalThis.document.hasFocus()
