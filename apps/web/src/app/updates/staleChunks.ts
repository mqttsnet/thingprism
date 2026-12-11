import type { Router } from 'vue-router'

/**
 * After the server is updated, a page that was already open still points at the old build's
 * lazily loaded files, which the new build no longer has. Opening another page then fails with
 * "Failed to fetch dynamically imported module". Load the page again instead, once: if that does not
 * help within a few seconds, the error is shown as usual.
 */
const KEY = 'tp.reload.stale-chunk'
const AGAIN_AFTER = 10_000

const CHUNK_ERROR = /Failed to fetch dynamically imported module|Importing a module script failed|error loading dynamically imported module|Unable to preload CSS/i

export function isChunkError(error: unknown): boolean {
  return error instanceof Error && CHUNK_ERROR.test(error.message)
}

function reloadOnce(path?: string): boolean {
  try {
    const last = Number(globalThis.sessionStorage?.getItem(KEY) ?? 0)
    if (Date.now() - last < AGAIN_AFTER) return false
    globalThis.sessionStorage?.setItem(KEY, String(Date.now()))
  } catch {
    return false
  }
  if (path) globalThis.location.assign(path)
  else globalThis.location.reload()
  return true
}

export function recoverFromStaleChunks(router: Router): void {
  globalThis.addEventListener?.('vite:preloadError', (event) => {
    if (reloadOnce()) event.preventDefault()
  })
  router.onError((error, to) => {
    if (isChunkError(error)) reloadOnce(to.fullPath)
  })
}
