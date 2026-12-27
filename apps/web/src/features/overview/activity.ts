import type { Schemas } from '@/shared/api/client'

export type Activity = Schemas['ActivityOut']
export type Source = Schemas['ActivitySource']

/**
 * What is going on now, as the page knows it: what the server said when it was asked, and every event
 * since. Nothing is guessed in between: numbers change only with an answer, or because a minute is over.
 */
export interface Now {
  sources: readonly Source[]
  /** When the server was asked. */
  since: number
  asked: { minuteTokens: number; today: Activity['today'] }
  answers: readonly Answer[]
}
export interface Answer {
  at: number
  source: string
  tokens: number
  /** Several answers that ended close together come as one. */
  count: number
}

const MINUTE = 60_000

export const nowOf = (activity: Activity, at: number): Now => ({
  sources: activity.sources,
  since: at,
  asked: { minuteTokens: activity.minute_tokens, today: activity.today },
  answers: [],
})

/** A source is new, different or gone. The others keep their places. */
export function withSource(now: Now, source: Source): Now {
  const rest = now.sources.filter((s) => s.id !== source.id)
  if (source.state === 'gone') return { ...now, sources: rest }
  const known = now.sources.some((s) => s.id === source.id)
  // The tokens of the last minute are counted here from now on.
  const kept = { ...source, minute_tokens: now.sources.find((s) => s.id === source.id)?.minute_tokens ?? source.minute_tokens }
  return { ...now, sources: known ? now.sources.map((s) => (s.id === source.id ? kept : s)) : [...rest, source] }
}

export const withAnswer = (now: Now, answer: Answer): Now => ({ ...now, answers: [...now.answers, answer] })

export function withAccount(now: Now, sourceId: string, accountId: string): Now {
  return { ...now, sources: now.sources.map((s) => (s.id === sourceId ? { ...s, account_id: accountId } : s)) }
}

const heardSince = (now: Now, from: number, source?: string) =>
  now.answers.filter((a) => a.at > from && (!source || a.source === source)).reduce((sum, a) => sum + a.tokens, 0)
/** What the server counted for the minute before it was asked leaves that minute bit by bit. */
const fading = (tokens: number, now: Now, at: number) => tokens * Math.max(0, 1 - (at - now.since) / MINUTE)

export const minuteOf = (now: Now, at: number, source?: Source): number =>
  Math.round(fading(source ? source.minute_tokens : now.asked.minuteTokens, now, at) + heardSince(now, at - MINUTE, source?.id))

export const todayOf = ({ asked, answers }: Now): Activity['today'] => ({
  tokens: asked.today.tokens + answers.reduce((sum, a) => sum + a.tokens, 0),
  requests: asked.today.requests + answers.reduce((sum, a) => sum + a.count, 0),
})

/** Whether a number still changes by itself, because a minute is not over yet. */
export const settling = (now: Now, at: number): boolean => minuteOf(now, at) > 0 || now.sources.some((s) => minuteOf(now, at, s) > 0)

const QUIET: readonly Source['state'][] = ['idle', 'open']

/** As many as there is room for: those where something happens first, in the order they came. */
export function shownSources(sources: readonly Source[], room: number): Source[] {
  const chosen = new Set([...sources.filter((s) => !QUIET.includes(s.state)), ...sources.filter((s) => QUIET.includes(s.state))].slice(0, room))
  return sources.filter((s) => chosen.has(s))
}
