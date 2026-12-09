/**
 * Word-level text diff (Myers). Chinese characters count one by one; Latin words, numbers and
 * runs of spaces stay whole, so a changed word shows as one change rather than letter by letter.
 */
export interface DiffPart {
  type: 'same' | 'add' | 'remove'
  text: string
}

const TOKEN = /[A-Za-z0-9_]+|\s+|[\s\S]/gu
const MAX_TOKENS = 4000

export function tokenize(text: string): string[] {
  return text.match(TOKEN) ?? []
}

export function diffText(before: string, after: string): DiffPart[] {
  const a = tokenize(before)
  const b = tokenize(after)
  if (a.length + b.length > MAX_TOKENS) {
    // Too long to compare usefully: show it as a replacement.
    return merge([
      ...(before ? [{ type: 'remove' as const, text: before }] : []),
      ...(after ? [{ type: 'add' as const, text: after }] : []),
    ])
  }
  return merge(myers(a, b))
}

function myers(a: string[], b: string[]): DiffPart[] {
  const n = a.length
  const m = b.length
  const max = n + m
  const offset = max + 1
  const v = new Array<number>(2 * max + 3).fill(0)
  const trace: number[][] = []
  for (let d = 0; d <= max; d++) {
    trace.push(v.slice())
    for (let k = -d; k <= d; k += 2) {
      let x = k === -d || (k !== d && v[offset + k - 1]! < v[offset + k + 1]!) ? v[offset + k + 1]! : v[offset + k - 1]! + 1
      let y = x - k
      while (x < n && y < m && a[x] === b[y]) {
        x++
        y++
      }
      v[offset + k] = x
      if (x >= n && y >= m) return backtrack(trace, a, b, offset)
    }
  }
  return []
}

function backtrack(trace: number[][], a: string[], b: string[], offset: number): DiffPart[] {
  const parts: DiffPart[] = []
  let x = a.length
  let y = b.length
  for (let d = trace.length - 1; d >= 0; d--) {
    const v = trace[d]!
    const k = x - y
    const prevK = k === -d || (k !== d && v[offset + k - 1]! < v[offset + k + 1]!) ? k + 1 : k - 1
    const prevX = v[offset + prevK]!
    const prevY = prevX - prevK
    while (x > prevX && y > prevY) {
      parts.push({ type: 'same', text: a[--x]! })
      y--
    }
    if (d > 0) {
      if (x === prevX) parts.push({ type: 'add', text: b[--y]! })
      else parts.push({ type: 'remove', text: a[--x]! })
    }
  }
  return parts.reverse()
}

function merge(parts: DiffPart[]): DiffPart[] {
  const out: DiffPart[] = []
  for (const part of parts) {
    const last = out[out.length - 1]
    if (last && last.type === part.type) last.text += part.text
    else out.push({ ...part })
  }
  return out
}
