/**
 * Version arithmetic and the "updated since you were last here" note. Versions are X.Y.Z with an
 * optional -prerelease (semantic versioning order: 1.0.0-rc.2 < 1.0.0-rc.10 < 1.0.0).
 */

type Key = [number, number, number, number, (number | string)[]]

function key(version: string): Key | null {
  const match = /^v?(\d+)\.(\d+)\.(\d+)(?:-([0-9A-Za-z.-]+))?(?:\+[0-9A-Za-z.-]+)?$/.exec(version.trim())
  if (!match) return null
  const [, major, minor, patch, pre] = match
  const parts = pre ? pre.split('.').map((p) => (/^\d+$/.test(p) ? Number(p) : p)) : []
  return [Number(major), Number(minor), Number(patch), pre ? 0 : 1, parts]
}

function comparePart(a: number | string, b: number | string): number {
  if (typeof a === 'number' && typeof b === 'number') return a - b
  if (typeof a === 'number') return -1
  if (typeof b === 'number') return 1
  return a < b ? -1 : a > b ? 1 : 0
}

/** Negative, zero or positive like a sort comparator; null when either is not a version. */
export function compareVersions(a: string, b: string): number | null {
  const x = key(a)
  const y = key(b)
  if (!x || !y) return null
  for (let i = 0; i < 4; i++) {
    const d = (x[i] as number) - (y[i] as number)
    if (d) return d
  }
  const [p, q] = [x[4], y[4]]
  for (let i = 0; i < Math.max(p.length, q.length); i++) {
    if (p[i] === undefined) return -1
    if (q[i] === undefined) return 1
    const d = comparePart(p[i]!, q[i]!)
    if (d) return d
  }
  return 0
}

export function isNewer(candidate: string, current: string): boolean {
  return (compareVersions(candidate, current) ?? 0) > 0
}

const SEEN_KEY = 'tp.version.seen'

/**
 * The version this browser last ran, when this page runs a newer one: the page then says
 * "已从 vA 更新到 vB" once. Remembers the current version either way.
 */
export function versionJump(current: string, storage: Pick<Storage, 'getItem' | 'setItem'> | undefined): string | null {
  if (!storage) return null
  try {
    const previous = storage.getItem(SEEN_KEY)
    storage.setItem(SEEN_KEY, current)
    return previous && isNewer(current, previous) ? previous : null
  } catch {
    return null
  }
}
