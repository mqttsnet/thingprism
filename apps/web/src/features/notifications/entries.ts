import type { NoticeFace } from '@/shared/ui/notices'
import { calendarDays } from '@/shared/lib/time'

import type { Announcement, Category, NotificationItem } from './api'
import type { CardAction } from './faces'
import type { Todo } from './todo'

/** One card in the bell or on the page 通知, whatever it comes from. */
export interface Entry {
  key: string
  /** Those of one kind that follow each other lie on one stack. */
  kind: Category
  face: NoticeFace
  at: string | null
  actions: readonly CardAction[]
  todo?: Todo
  item?: NotificationItem
  announcement?: Announcement
}

export interface Stack {
  /** The same one while cards come and go: an opened stack stays open. */
  key: string
  entries: Entry[]
}

/** 今天 and 更早, each with what follows one another in stacks; newest first. */
export function byDay(entries: readonly Entry[], now: Date): { today: Stack[]; earlier: Stack[] } {
  const sorted = [...entries].sort((a, b) => (b.at ?? '').localeCompare(a.at ?? ''))
  const isToday = (entry: Entry) => !!entry.at && calendarDays(entry.at, now) >= 0
  return { today: stacks(sorted.filter(isToday)), earlier: stacks(sorted.filter((entry) => !isToday(entry))) }
}

function stacks(entries: readonly Entry[]): Stack[] {
  const found: Entry[][] = []
  for (const entry of entries) {
    const last = found.at(-1)
    if (last?.[0]?.kind === entry.kind) last.push(entry)
    else found.push([entry])
  }
  // Counted from the oldest, since new ones come on top.
  const seen = new Map<string, number>()
  const named = found.reverse().map((stack) => {
    const { kind } = stack[0]!
    seen.set(kind, (seen.get(kind) ?? 0) + 1)
    return { key: `${kind}-${seen.get(kind)}`, entries: stack }
  })
  return named.reverse()
}
