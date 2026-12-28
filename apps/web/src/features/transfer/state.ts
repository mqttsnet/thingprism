import type { AccountCheck, CheckRow, IfHere, IncomingAccount, Move } from './api'

/** What the answers of the server mean for the person who imports. */

export const PASSWORD_LEAST = 8
/** How long a moved sign-in can be taken in; the server has the last word. */
export const USE_DAYS = 6

export type Arrives = 'carried' | 'key' | 'needed' | 'used' | 'some'

/** How ready an account is once it is here: at once, after signing in, or partly. */
export function arrives(account: Pick<IncomingAccount, 'logins'>): Arrives {
  const kinds = new Set(account.logins.map((l) => l.sign_in))
  const byHand = (['needed', 'used'] as const).filter((k) => kinds.has(k))
  if (!byHand[0]) return kinds.has('carried') ? 'carried' : 'key'
  return byHand.length === kinds.size ? byHand[0] : 'some'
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

export type MoveStep = 'packing' | 'ready' | 'away' | 'works' | 'tooOld' | 'failed' | 'arrived' | 'returned'

/** Where a move is, for the person who began it. Out of a file that is too old they can come back; what works on
 *  another computer of this server cannot. */
export function stepOf(move: (Pick<Move, 'state' | 'may_come_back'> & { items: readonly Pick<Move['items'][number], 'state' | 'taken'>[] }) | undefined): MoveStep {
  if (!move) return 'packing'
  if (move.state === 'away') {
    if (move.items.every((i) => i.state === 'failed' || i.taken)) return 'works'
    return move.may_come_back ? 'tooOld' : 'away'
  }
  return move.state === 'back' ? 'returned' : move.state
}

export type MoveWords = MoveStep | 'returning' | 'returnsLater' | 'deleting' | 'deletesLater'

/** What to say about it. Nothing counts as done before the computer the sign-ins are on has said so. `late`: it
 *  has not answered for some seconds, so it may be off. */
export function wordsOf(step: MoveStep, waiting: boolean, late: boolean): MoveWords {
  if (waiting && step === 'returned') return late ? 'returnsLater' : 'returning'
  if (waiting && step === 'arrived') return late ? 'deletesLater' : 'deleting'
  return step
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
