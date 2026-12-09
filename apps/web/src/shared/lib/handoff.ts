/**
 * Hand files from a command (the 新建 menu, ⌘K) to the page it opens. Files cannot travel in a URL,
 * so the command parks them here under a key and opens the page with a query flag; the page takes
 * them once.
 */
const parked = new Map<string, File[]>()

export function handOff(key: string, files: File[]): void {
  parked.set(key, files)
}

export function takeHandOff(key: string): File[] {
  const files = parked.get(key) ?? []
  parked.delete(key)
  return files
}
