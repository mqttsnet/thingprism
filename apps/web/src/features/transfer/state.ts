import type { AccountCheck, CheckRow, IfHere, IncomingAccount, Move } from './api'

/** What the answers of the server mean for the person who imports. */

export const PASSWORD_LEAST = 8
/** How long a moved sign-in can be taken in; the server has the last word. */
export const USE_DAYS = 6

export type Arrives = 'carried' | 'key' | 'needed' | 'some'

/** How ready an account is once it is here: at once, after signing in, or partly. */
export function arrives(account: Pick<IncomingAccount, 'logins'>): Arrives {
  const kinds = new Set(account.logins.map((l) => l.sign_in))
  if (!kinds.has('needed')) return kinds.has('carried') ? 'carried' : 'key'
  return kinds.size === 1 ? 'needed' : 'some'
}

/** Accounts to bring, with what to do about one that is here. */
export interface Choice {
  chosen: ReadonlySet<string>
  ifHere: Readonly<Record<string, IfHere>>
}

/** Everything new is ticked. What is here already is left alone unless somebody says otherwise. */
export function firstChoice(accounts: readonly IncomingAccount[]): Choice {
  return {
    chosen: new Set(accounts.filter((a) => !a.problem && !a.here).map((a) => a.key)),
    ifHere: Object.fromEntries(accounts.filter((a) => a.here).map((a) => [a.key, 'skip' as const])),
  }
}

/** The accounts the server is asked to bring; skipping one is the same as leaving it out. */
export function wanted(accounts: readonly IncomingAccount[], choice: Choice): { key: string; if_here: IfHere }[] {
  return accounts
    .filter((a) => !a.problem)
    .flatMap((a) => {
      const if_here = choice.ifHere[a.key] ?? 'skip'
      const bring = a.here ? if_here !== 'skip' : choice.chosen.has(a.key)
      return bring ? [{ key: a.key, if_here }] : []
    })
}

export type NoteKind = 'country' | 'proxy' | 'hardware' | 'moved'

/** The one thing worth saying below the table: the greatest risk first. */
export function noteOf(checks: readonly AccountCheck[]): { kind: NoteKind; check?: AccountCheck } {
  const abroad = checks.find((c) => c.country_changed)
  if (abroad) return { kind: 'country', check: abroad }
  const unreachable = checks.find((c) => c.problem)
  if (unreachable) return { kind: 'proxy', check: unreachable }
  const differs = (c: AccountCheck) => c.rows.some((r) => isHardware(r) && r.verdict === 'different')
  const other = checks.find(differs)
  return other ? { kind: 'hardware', check: other } : { kind: 'moved' }
}

export const isHardware = (row: Pick<CheckRow, 'item'>) => row.item === 'webgl' || row.item === 'canvas'

export type MoveStep = 'packing' | 'ready' | 'away' | 'tooOld' | 'failed' | 'arrived' | 'returned'

/** Where a move is, for the person who began it. A file that is too old can come back. */
export function stepOf(move: Pick<Move, 'state' | 'may_come_back'> | undefined): MoveStep {
  if (!move) return 'packing'
  if (move.state === 'away') return move.may_come_back ? 'tooOld' : 'away'
  return move.state === 'back' ? 'returned' : move.state
}

/**
 * Whether the server runs on the computer this page is open on: always so in the desktop app. Anywhere
 * else the file and its password travel, and the person should know to whom.
 */
export function serverIsHere(hostname: string): boolean {
  return hostname === 'localhost' || hostname.endsWith('.localhost') || hostname === '[::1]' || /^127(\.\d{1,3}){3}$/.test(hostname)
}

/** A file's bytes as the server takes them. */
export function toBase64(bytes: Uint8Array): string {
  let text = ''
  // In pieces: a call with a million arguments fails.
  for (let at = 0; at < bytes.length; at += 0x8000) text += String.fromCharCode(...bytes.subarray(at, at + 0x8000))
  return btoa(text)
}
