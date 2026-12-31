/** Lightweight client-side pinning helpers for keeping favorite accounts and pools at the top. */

export function parsePinned(raw: string): Set<string> {
  return new Set(
    raw
      .split(',')
      .map((s) => s.trim())
      .filter(Boolean),
  )
}

export function togglePinned(raw: string, id: string): string {
  const set = parsePinned(raw)
  if (!set.delete(id)) set.add(id)
  return [...set].join(',')
}

/** Stable partition placing pinned items ahead of unpinned ones without changing relative order. */
export function pinnedFirst<T extends { id: string }>(items: readonly T[], pinned: ReadonlySet<string>): T[] {
  if (!pinned.size) return [...items]
  const top: T[] = []
  const rest: T[] = []
  for (const item of items) {
    if (pinned.has(item.id)) top.push(item)
    else rest.push(item)
  }
  return [...top, ...rest]
}
