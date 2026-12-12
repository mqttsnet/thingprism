/**
 * Downloads in the desktop app. A browser shows its own download bar; the desktop shell saves the
 * file to the Downloads folder and then tells the page with a `thingprism:download` event (see
 * `main_window` in apps/desktop/src-tauri/src/main.rs), so the page can say where it went.
 */
export interface FinishedDownload {
  ok: boolean
  /** The file name it was saved under, which may end in " (1)" when the name was taken. */
  name: string | null
  path: string | null
}

const EVENT = 'thingprism:download'

function parse(detail: unknown): FinishedDownload | null {
  if (!detail || typeof detail !== 'object') return null
  const { ok, name, path } = detail as Record<string, unknown>
  if (typeof ok !== 'boolean') return null
  return { ok, name: typeof name === 'string' ? name : null, path: typeof path === 'string' ? path : null }
}

/** Calls `handler` for each download the desktop shell finishes. Returns the function that stops it. */
export function onDownloadFinished(handler: (download: FinishedDownload) => void): () => void {
  const listener = (event: Event) => {
    const download = parse((event as CustomEvent).detail)
    if (download) handler(download)
  }
  globalThis.addEventListener(EVENT, listener)
  return () => globalThis.removeEventListener(EVENT, listener)
}
