import { describe, expect, it } from 'vitest'

import cases from '../cases.json'
import { AUTO, type BoardContent } from '../content'
import { accountOf, backText, countWindows, nextReset, standingOf, tokenParts } from './figures'

/** The widgets of macOS are tested against the same file. */
interface Case {
  name: string
  content: BoardContent
  says: {
    account: string | null
    standings: Record<string, { left: number | null; value: string; unit: string; level: string; pressing: boolean; note?: string; back?: string }>
    next_reset: string | null
    tokens?: string
    windows?: { busy: number; waiting: number; idle: number }
  }
}

const now = new Date(cases.now)

describe('what a content has to say, wherever it is drawn', () => {
  it.each(cases.cases as unknown as Case[])('$name', ({ content, says }) => {
    expect(accountOf(content, AUTO)?.id ?? null).toBe(says.account)
    expect(content.accounts.map((a) => a.id)).toEqual(Object.keys(says.standings))
    for (const account of content.accounts) {
      const { back, note = backText(back!, now), ...rest } = says.standings[account.id]!
      expect(standingOf(account, content.low, now)).toEqual({ ...rest, note })
    }
    expect(nextReset(content, now)?.account.id ?? null).toBe(says.next_reset)
    if (says.tokens) expect(Object.values(tokenParts(content.tokens!.today)).join('')).toBe(says.tokens)
    if (says.windows) expect(countWindows(content)).toMatchObject(says.windows)
  })
})
