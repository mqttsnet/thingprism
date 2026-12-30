import type { Source } from '../activity'
import type { Row } from '../rows'

export interface DemoTarget {
  key: string
  accountId: string | null
  poolId: string | null
  name: string
  color: string
}

export interface DemoSetup {
  sources: Source[]
  targets: DemoTarget[]
}

export type DemoAction =
  | { kind: 'request'; sourceId: string; targetIndex: number; requestId: string; caption?: 'uses' }
  | { kind: 'first_output'; sourceId: string; targetIndex: number; requestId: string }
  | { kind: 'answer'; sourceId: string; targetIndex: number; requestId: string; tokens: number }
  | { kind: 'reroute'; sourceId: string; fromIndex: number; toIndex: number; requestId: string }
  | { kind: 'switch'; sourceId: string; fromIndex: number; toIndex: number }

export interface DemoCue {
  atMs: number
  action: DemoAction
}

export interface DemoLabels {
  work: string
  gateway: string
  chat: string
}

const DEMO_WORK_ID = 'demo:work'
const DEMO_APP_ID = 'demo:app'
const DEMO_CHAT_ID = 'demo:chat'

/** Extract usable right-side target rows from the current Overview list so the preview matches real accounts/pools. */
export function demoTargetsOf(
  rows: readonly Row[],
  colorOf: (accountColor: string | null | undefined) => string,
): DemoTarget[] {
  const ready: DemoTarget[] = []
  const fallback: DemoTarget[] = []
  for (const row of rows) {
    if (row.kind === 'pool') {
      ready.push({
        key: row.key,
        accountId: row.current?.logins[0]?.account_id ?? row.current?.id ?? null,
        poolId: row.pool.id,
        name: row.pool.name,
        color: colorOf(row.current?.color),
      })
    } else {
      const target: DemoTarget = {
        key: row.key,
        accountId: row.account.logins[0]?.account_id ?? row.account.id,
        poolId: null,
        name: row.account.name,
        color: colorOf(row.account.color),
      }
      if (!row.stuck) ready.push(target)
      else fallback.push(target)
    }
  }
  return ready.length ? ready : fallback
}

/** Build ephemeral preview sources bound to the workspace's own accounts/pools (never touches real metrics). */
export function buildDemoSetup(
  rows: readonly Row[],
  labels: DemoLabels,
  colorOf: (accountColor: string | null | undefined) => string,
): DemoSetup | null {
  const targets = demoTargetsOf(rows, colorOf)
  if (!targets.length) return null
  const primary = targets[0]!
  const secondary = targets[1] ?? primary
  const tertiary = targets[2]

  const sources: Source[] = [
    {
      id: DEMO_WORK_ID,
      kind: 'window',
      name: labels.work,
      tool: 'run',
      state: 'busy',
      account_id: primary.accountId,
      pool_id: primary.poolId,
      minute: [{ ago: 8, tokens: 2400 }],
      reason: null,
    },
  ]

  if (targets.length >= 2) {
    sources.push({
      id: DEMO_APP_ID,
      kind: 'app',
      name: labels.gateway,
      tool: 'gate',
      state: 'busy',
      account_id: secondary.accountId,
      pool_id: secondary.poolId,
      minute: [{ ago: 12, tokens: 1600 }],
      reason: null,
    })
  }

  if (tertiary) {
    sources.push({
      id: DEMO_CHAT_ID,
      kind: 'chat',
      name: tertiary.name || labels.chat,
      tool: 'chat',
      state: 'open',
      account_id: tertiary.accountId,
      pool_id: tertiary.poolId,
      minute: [],
      reason: null,
    })
  }

  return { sources, targets }
}

/** Cycle duration (ms) for looping the interactive Prism preview. */
export const DEMO_LOOP_MS = 10_800
export const DEMO_SOLO_LOOP_MS = 4_800

/**
 * Choreograph the signature ThingPrism light-flow sequence:
 * 1) White beam enters prism → refracts into account colour → waiting ring → streaming answer dots.
 * 2) When 2+ rows exist: 429 amber bounce-back into prism → refracts into fallback account.
 * 3) When 2+ rows exist: smooth 760ms quartic beam swing with colour cross-fade on account switch.
 */
export function buildDemoCues(targetCount: number, cycle: number): { cues: DemoCue[]; durationMs: number } {
  const tag = (n: number) => `demo-${cycle}-${n}`
  if (targetCount < 2) {
    return {
      durationMs: DEMO_SOLO_LOOP_MS,
      cues: [
        { atMs: 120, action: { kind: 'request', sourceId: DEMO_WORK_ID, targetIndex: 0, requestId: tag(1), caption: 'uses' } },
        { atMs: 1150, action: { kind: 'first_output', sourceId: DEMO_WORK_ID, targetIndex: 0, requestId: tag(1) } },
        { atMs: 1650, action: { kind: 'answer', sourceId: DEMO_WORK_ID, targetIndex: 0, requestId: tag(1), tokens: 2400 } },
      ],
    }
  }

  const cues: DemoCue[] = [
    // Phase 1: Clean request beam → glass refraction → streaming answer dots
    { atMs: 120, action: { kind: 'request', sourceId: DEMO_WORK_ID, targetIndex: 0, requestId: tag(1), caption: 'uses' } },
    { atMs: 1050, action: { kind: 'first_output', sourceId: DEMO_WORK_ID, targetIndex: 0, requestId: tag(1) } },
    { atMs: 1500, action: { kind: 'answer', sourceId: DEMO_WORK_ID, targetIndex: 0, requestId: tag(1), tokens: 2800 } },

    // Phase 2: 429 rate-limit refusal → amber bounce-back through prism → reroute to backup account
    { atMs: 2600, action: { kind: 'request', sourceId: DEMO_APP_ID, targetIndex: 1, requestId: tag(2) } },
    { atMs: 3150, action: { kind: 'reroute', sourceId: DEMO_APP_ID, fromIndex: 1, toIndex: 0, requestId: tag(2) } },
    { atMs: 4750, action: { kind: 'answer', sourceId: DEMO_APP_ID, targetIndex: 0, requestId: tag(2), tokens: 1900 } },

    // Phase 3: Auto-switch smooth quartic beam swing (Account A → Account B)
    { atMs: 6300, action: { kind: 'switch', sourceId: DEMO_WORK_ID, fromIndex: 0, toIndex: 1 } },
    { atMs: 7250, action: { kind: 'request', sourceId: DEMO_WORK_ID, targetIndex: 1, requestId: tag(3) } },
    { atMs: 8300, action: { kind: 'answer', sourceId: DEMO_WORK_ID, targetIndex: 1, requestId: tag(3), tokens: 2600 } },

    // Phase 4: Gently swing back for seamless next cycle
    { atMs: 9900, action: { kind: 'switch', sourceId: DEMO_WORK_ID, fromIndex: 1, toIndex: 0 } },
  ]
  return { cues, durationMs: DEMO_LOOP_MS }
}
