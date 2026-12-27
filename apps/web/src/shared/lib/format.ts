const UNITS = ['B', 'KB', 'MB', 'GB']

export function formatBytes(bytes: number): string {
  let value = bytes
  let unit = 0
  while (value >= 1024 && unit < UNITS.length - 1) {
    value /= 1024
    unit += 1
  }
  return `${unit === 0 ? value : value.toFixed(value < 10 ? 1 : 0)} ${UNITS[unit]}`
}

/** Token counts as people read them: 812, 6.1k, 18k, 1.2M. `fine` shows a digit more, for one that is watched. */
export function formatTokens(count: number, fine = false): string {
  if (count < 1000) return String(count)
  if (count < 1_000_000) return `${fine ? (count / 1000).toFixed(1) : trim(count / 1000)}k`
  return `${fine ? (count / 1_000_000).toFixed(2) : trim(count / 1_000_000)}M`
}

const trim = (value: number) => (value < 100 ? value.toFixed(1).replace(/\.0$/, '') : Math.round(value).toString())
