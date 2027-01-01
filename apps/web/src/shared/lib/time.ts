import { locale, t } from '../i18n/text'

/** Times as people say them, in the interface language. `now` always comes from outside. */

const MINUTE = 60_000
const HOUR = 60 * MINUTE
const DAY = 24 * HOUR

/** Formatters are slow to make and lists use hundreds of them: one per language and kind. */
const formatters = new Map<string, Intl.DateTimeFormat>()

function format(kind: string, options: Intl.DateTimeFormatOptions, date: Date): string {
  const key = `${locale.value} ${kind}`
  let formatter = formatters.get(key)
  if (!formatter) formatters.set(key, (formatter = new Intl.DateTimeFormat(locale.value, options)))
  return formatter.format(date)
}

const toDate = (value: string | Date) => (typeof value === 'string' ? new Date(value) : value)

export const clockText = (value: string | Date) =>
  format('clock', { hour: '2-digit', minute: '2-digit', hour12: false }, toDate(value))
export const dayText = (value: string | Date) => format('day', { month: 'short', day: 'numeric' }, toDate(value))
const weekdayText = (date: Date) => format('weekday', { weekday: 'short' }, date)
export const dateTimeText = (value: string | Date) => format('full', { dateStyle: 'medium', timeStyle: 'short' }, toDate(value))

/** Whole calendar days from `now` to `value`: 0 today, 1 tomorrow, -1 yesterday. */
export function calendarDays(value: string | Date, now: Date): number {
  const start = (d: Date) => new Date(d.getFullYear(), d.getMonth(), d.getDate()).getTime()
  return Math.round((start(toDate(value)) - start(now)) / DAY)
}

/** When something comes back: 「40 分钟后」, 「2 小时后」, 「周四」, 「1月27日」. */
export function untilText(value: string | Date, now: Date): string {
  const date = toDate(value)
  const left = date.getTime() - now.getTime()
  if (left <= MINUTE) return t('time.soon')
  if (left < HOUR) return t('time.inMinutes', { count: Math.round(left / MINUTE) })
  if (left < 12 * HOUR) return t('time.inHours', { count: Math.round(left / HOUR) })
  const days = calendarDays(date, now)
  if (days <= 0) return t('time.todayAt', { time: clockText(date) })
  if (days < 7) return days === 1 ? t('time.tomorrow') : weekdayText(date)
  return dayText(date)
}

/** How long until `at`: 「40 分钟」, 「2 小时 14 分」, 「5 天」; null once it is over or nearly so. */
export function spanText(at: string | Date, now: Date): string | null {
  const minutes = Math.round((toDate(at).getTime() - now.getTime()) / MINUTE)
  if (!(minutes >= 1)) return null
  if (minutes < 60) return t('time.minutes', { count: minutes })
  const hours = Math.floor(minutes / 60)
  if (hours >= 24) return t('time.days', { count: Math.round(minutes / (24 * 60)) })
  // Far away the minutes only make it restless.
  return minutes % 60 && hours < 10 ? t('time.hoursMinutes', { hours, minutes: minutes % 60 }) : t('time.hours', { count: hours })
}

/** When something comes back, to be counted down: 「2 小时 14 分后」. What is over is no longer ahead. */
export function comesBackText(value: string | Date, now: Date): string {
  const span = spanText(value, now)
  if (span) return t('time.inSpan', { span })
  return toDate(value) < now ? momentText(value, now) : t('time.soon')
}

/** How long until then, down to the second in the last hour: for a text that is renewed. Null when it has passed. */
export function countdownText(value: string | Date, now: Date): string | null {
  const seconds = Math.round((toDate(value).getTime() - now.getTime()) / 1000)
  if (!(seconds > 0)) return null
  const [days, hours, minutes] = [Math.floor(seconds / 86_400), Math.floor(seconds / 3600) % 24, Math.floor(seconds / 60) % 60]
  if (days) return hours ? t('time.daysHours', { days, hours }) : t('time.days', { count: days })
  if (hours) return minutes ? t('time.hoursMinutes', { hours, minutes }) : t('time.hours', { count: hours })
  return t('time.minutesSeconds', { minutes, seconds: String(seconds % 60).padStart(2, '0') })
}

/** The same as a time of day, for words that stay as they are while time goes on: 「16:20」, 「明天 09:00」. */
export function momentText(value: string | Date, now: Date): string {
  const days = calendarDays(value, now)
  if (days === 0) return t('time.atClock', { time: clockText(value) })
  if (days < -1 || days > 6) return dayText(value)
  const day = days === 1 ? t('time.tomorrow') : days === -1 ? t('time.yesterday') : weekdayText(toDate(value))
  return t('time.onDayAt', { day, time: clockText(value) })
}

/** When something happened: 「刚刚」, 「5 分钟前」, 「今天 14:20」, 「昨天 09:12」, 「12月21日」. */
export function sinceText(value: string | Date | null | undefined, now: Date): string {
  if (!value) return t('time.never')
  const date = toDate(value)
  const ago = now.getTime() - date.getTime()
  if (ago < MINUTE) return t('time.now')
  if (ago < HOUR) return t('time.minutesAgo', { count: Math.floor(ago / MINUTE) })
  const days = calendarDays(date, now)
  if (days === 0) return t('time.todayAt', { time: clockText(date) })
  if (days === -1) return t('time.yesterdayAt', { time: clockText(date) })
  return dayText(date)
}

/** When something happened, under a heading that says the day: 「25 分钟前」, 「3 小时前」, 「昨天 21:40」. */
export function agoText(value: string | Date, now: Date): string {
  const ago = now.getTime() - toDate(value).getTime()
  return ago >= HOUR && calendarDays(value, now) === 0 ? t('time.hoursAgo', { count: Math.floor(ago / HOUR) }) : sinceText(value, now)
}

/** Short time for lists: the clock today, the day before that. */
export function stampText(value: string | Date, now: Date): string {
  const days = calendarDays(value, now)
  return days === 0 ? clockText(value) : days === -1 ? t('time.yesterday') : dayText(value)
}

/** How long something has been going on: 「42 分钟」, 「1 小时 20 分」. */
export function durationText(from: string | Date, now: Date): string {
  const minutes = Math.max(0, Math.floor((now.getTime() - toDate(from).getTime()) / MINUTE))
  if (minutes < 1) return t('time.now')
  if (minutes < 60) return t('time.minutes', { count: minutes })
  const hours = Math.floor(minutes / 60)
  if (hours >= 24) return t('time.days', { count: Math.floor(hours / 24) })
  return minutes % 60 ? t('time.hoursMinutes', { hours, minutes: minutes % 60 }) : t('time.hours', { count: hours })
}

/** How long a step took: 「86 ms」, 「4.2 秒」. */
export function elapsedText(ms: number | null | undefined): string {
  if (ms == null) return ''
  return ms < 1000 ? t('time.milliseconds', { value: Math.round(ms) }) : t('time.seconds', { value: (ms / 1000).toFixed(1) })
}

/** Days until a date without a time (an expiry); null when there is none. */
export function daysLeft(date: string | null | undefined, now: Date): number | null {
  return date ? calendarDays(new Date(`${date}T00:00:00`), now) : null
}

export function expiryText(days: number): string {
  if (days < 0) return t('time.expired')
  return days === 0 ? t('time.expiresToday') : t('time.expiresIn', { count: days })
}
