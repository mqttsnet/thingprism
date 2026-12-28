/**
 * Somebody who wants notifications on every computer gets them from the server for every page. The tabs
 * of one browser agree here which of them shows one, and that none does so again.
 */
const KEY = 'thingprism.shown'
const KEPT = 50

function shown(): string[] {
  try {
    const list: unknown = JSON.parse(globalThis.localStorage?.getItem(KEY) ?? '[]')
    return Array.isArray(list) ? list.filter((id) => typeof id === 'string') : []
  } catch {
    return []
  }
}

function take(id: string): boolean {
  const list = shown()
  if (list.includes(id)) return false
  try {
    globalThis.localStorage?.setItem(KEY, JSON.stringify([...list, id].slice(-KEPT)))
  } catch {
    // Private mode: this page alone.
  }
  return true
}

/** Whether this page is the one to show it. */
export async function mine(id: string): Promise<boolean> {
  const locks = globalThis.navigator?.locks
  return locks ? locks.request('thingprism-shown', () => take(id)) : take(id)
}
