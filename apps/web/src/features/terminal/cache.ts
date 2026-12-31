import type { FitAddon } from '@xterm/addon-fit'
import type { Terminal } from '@xterm/xterm'

/**
 * Detached xterm.js instances kept briefly in memory so switching routes or closing and reopening a
 * terminal sheet preserves scrollback without flicker. Bounded by count and idle TTL; nothing is ever
 * persisted to disk or storage.
 */
export interface TerminalHooks {
  onKey: (event: KeyboardEvent) => boolean
  onData: (data: string) => void
  onLink: (address: string | null) => void
}

export interface CachedTerminal {
  key: string
  terminal: Terminal
  fit: FitAddon
  element: HTMLElement
  hooks: TerminalHooks
  timer?: ReturnType<typeof setTimeout>
}

export interface CacheOptions {
  max?: number
  idleMs?: number
}

const DEFAULT_MAX = 6
const DEFAULT_IDLE_MS = 15 * 60_000

export function createTerminalCache({ max = DEFAULT_MAX, idleMs = DEFAULT_IDLE_MS }: CacheOptions = {}) {
  const entries = new Map<string, CachedTerminal>()

  function disposeEntry(entry: CachedTerminal) {
    if (entry.timer) clearTimeout(entry.timer)
    entry.element.remove()
    entry.terminal.dispose()
  }

  function take(key: string): CachedTerminal | undefined {
    const entry = entries.get(key)
    if (!entry) return undefined
    if (entry.timer) {
      clearTimeout(entry.timer)
      entry.timer = undefined
    }
    entries.delete(key)
    return entry
  }

  function park(entry: CachedTerminal) {
    const existing = entries.get(entry.key)
    if (existing && existing !== entry) {
      disposeEntry(existing)
      entries.delete(entry.key)
    }
    // Detach from the leaving Vue tree while keeping xterm's DOM & scrollback intact.
    entry.element.remove()
    entry.hooks.onKey = () => true
    entry.hooks.onData = () => undefined
    entry.hooks.onLink = () => undefined
    entry.timer = setTimeout(() => {
      const current = entries.get(entry.key)
      if (current === entry) {
        entries.delete(entry.key)
        disposeEntry(entry)
      }
    }, idleMs)
    entries.set(entry.key, entry)
    while (entries.size > max) {
      const oldestKey = entries.keys().next().value
      if (!oldestKey) break
      const oldest = entries.get(oldestKey)
      entries.delete(oldestKey)
      if (oldest) disposeEntry(oldest)
    }
  }

  function drop(key: string) {
    const entry = entries.get(key)
    if (!entry) return
    entries.delete(key)
    disposeEntry(entry)
  }

  function clear() {
    for (const entry of entries.values()) disposeEntry(entry)
    entries.clear()
  }

  return { take, park, drop, clear, size: () => entries.size }
}

export const terminalCache = createTerminalCache()
export const terminalKey = (workspaceId: string, windowId: string) => `${workspaceId}:${windowId}`
