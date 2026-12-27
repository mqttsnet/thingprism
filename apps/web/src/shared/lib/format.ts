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

const dateTime = new Intl.DateTimeFormat('zh-CN', { dateStyle: 'medium', timeStyle: 'short' })

/** "刚刚", "5 分钟前", "3 小时前", otherwise the date and time. */
export function formatTime(value: string | Date, now: Date = new Date()): string {
  const date = typeof value === 'string' ? new Date(value) : value
  const seconds = Math.round((now.getTime() - date.getTime()) / 1000)
  if (seconds < 45) return '刚刚'
  if (seconds < 3600) return `${Math.round(seconds / 60)} 分钟前`
  if (seconds < 86400 && date.getDate() === now.getDate()) return `${Math.round(seconds / 3600)} 小时前`
  return dateTime.format(date)
}

export function formatDateTime(value: string | Date): string {
  return dateTime.format(typeof value === 'string' ? new Date(value) : value)
}

/** formatTime in another interface language (Chinese keeps formatTime's wording). */
export function formatTimeIn(locale: string, value: string | Date, now: Date = new Date()): string {
  if (locale.startsWith('zh')) return formatTime(value, now)
  const date = typeof value === 'string' ? new Date(value) : value
  const seconds = Math.round((now.getTime() - date.getTime()) / 1000)
  const relative = new Intl.RelativeTimeFormat(locale, { numeric: 'auto' })
  if (seconds < 45) return relative.format(0, 'second')
  if (seconds < 3600) return relative.format(-Math.round(seconds / 60), 'minute')
  if (seconds < 86400 && date.getDate() === now.getDate()) return relative.format(-Math.round(seconds / 3600), 'hour')
  return formatDateTimeIn(locale, date)
}

export function formatDateTimeIn(locale: string, value: string | Date): string {
  const date = typeof value === 'string' ? new Date(value) : value
  return new Intl.DateTimeFormat(locale, { dateStyle: 'medium', timeStyle: 'short' }).format(date)
}
