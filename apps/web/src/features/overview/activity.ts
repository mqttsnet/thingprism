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
  asked: { today: Activity['today'] }
  /** What the server knew of the last minute: of everything, and of each source. */
  before: { all: readonly Spent[]; of: ReadonlyMap<string, readonly Spent[]> }
  answers: readonly Answer[]
}
interface Spent {
  at: number
  tokens: number
}
export interface Answer extends Spent {
  source: string
  /** The login it was taken from. */
  account?: string | null
  /** Several answers that ended close together come as one. */
  count: number
}

const MINUTE = 60_000

const spentIn = (minute: Source['minute'], at: number): Spent[] => (minute ?? []).map(({ ago, tokens }) => ({ at: at - ago * 1000, tokens }))

export const nowOf = (activity: Activity, at: number): Now => ({
  sources: activity.sources,
  since: at,
  asked: { today: activity.today },
  before: { all: spentIn(activity.minute, at), of: new Map(activity.sources.map((s) => [s.id, spentIn(s.minute, at)])) },
  answers: [],
})

/** A source is new, different or gone. The others keep their places. */
export function withSource(now: Now, source: Source): Now {
  const rest = now.sources.filter((s) => s.id !== source.id)
  if (source.state === 'gone') return { ...now, sources: rest }
  const known = now.sources.find((s) => s.id === source.id)
  // Between two requests an application keeps to the account of the last one.
  const kept = known && { ...source, account_id: source.account_id ?? (source.kind === 'app' ? known.account_id : null) }
  return { ...now, sources: kept ? now.sources.map((s) => (s.id === source.id ? kept : s)) : [...rest, source] }
}

export const withAnswer = (now: Now, answer: Answer): Now => ({ ...now, answers: [...now.answers, answer] })

export function withAccount(now: Now, sourceId: string, accountId: string): Now {
  return { ...now, sources: now.sources.map((s) => (s.id === sourceId ? { ...s, account_id: accountId } : s)) }
}

const sum = (list: readonly Spent[], from: number) => list.reduce((all, one) => (one.at > from ? all + one.tokens : all), 0)

/** Each answer counts for one minute from when it ended, whether the server told of it or an event did. */
export const minuteOf = (now: Now, at: number, source?: Source): number =>
  sum(source ? (now.before.of.get(source.id) ?? []) : now.before.all, at - MINUTE) +
  sum(source ? now.answers.filter((a) => a.source === source.id) : now.answers, at - MINUTE)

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
