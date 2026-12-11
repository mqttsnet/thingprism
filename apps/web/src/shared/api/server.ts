import type { Middleware } from 'openapi-fetch'
import { reactive } from 'vue'

/** Every API response names the server version that answered (see core/health.py). */
export const VERSION_HEADER = 'X-ThingPrism-Version'

/**
 * What the page last heard from the server: the version that answered, and whether requests
 * reach it at all. The API client keeps it current; app/updates shows a notice when the server was
 * updated after this page loaded, or while it cannot be reached (restarting for an update).
 */
export const server = reactive({
  version: null as string | null,
  reachable: true,
  /** When requests started failing to reach the server (ms since epoch). */
  lostAt: null as number | null,
})

export function heard(response: Response): void {
  server.reachable = true
  server.lostAt = null
  const version = response.headers.get(VERSION_HEADER)
  if (version) server.version = version
}

export function lost(): void {
  if (!server.reachable) return
  server.reachable = false
  server.lostAt = Date.now()
}

/** Ask the server whether it is back. Health needs no sign-in and changes nothing. */
export async function probe(): Promise<boolean> {
  try {
    const response = await fetch('/api/health', { cache: 'no-store', credentials: 'same-origin' })
    if (!response.ok) return false
    heard(response)
    return true
  } catch {
    return false
  }
}

export const serverMiddleware: Middleware = {
  onResponse({ response }) {
    // A proxy in front may answer 502 while the server restarts; only ThingPrism sets the header.
    if (response.headers.has(VERSION_HEADER)) heard(response)
    else if (response.status === 502 || response.status === 503 || response.status === 504) lost()
    return response
  },
  onError({ error }) {
    // fetch rejects with a TypeError when the server cannot be reached; aborts are not that.
    if (error instanceof TypeError) lost()
  },
}
