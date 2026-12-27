/** Waiting for the server to be back after it was asked to restore a backup. */

const EVERY_MS = 1_000
/** It ends within seconds; if it never went away, it did not restart at all. */
const LEAVES_WITHIN = 20

export type ServerState = 'leaving' | 'away' | 'back' | 'stayed'

/** What one more look says: it has to have been away before being there means that it is back. */
export function next(state: ServerState, answers: boolean, looks: number): ServerState {
  if (state === 'back' || state === 'stayed') return state
  if (!answers) return 'away'
  if (state === 'away') return 'back'
  return looks >= LEAVES_WITHIN ? 'stayed' : 'leaving'
}

async function answers(): Promise<boolean> {
  try {
    return (await fetch('/api/health', { cache: 'no-store' })).ok
  } catch {
    return false
  }
}

/** Resolves when the server is back; a large restore may take minutes. */
export async function untilBack(): Promise<'back' | 'stayed'> {
  let state: ServerState = 'leaving'
  for (let looks = 0; ; looks++) {
    await new Promise((resolve) => setTimeout(resolve, EVERY_MS))
    state = next(state, await answers(), looks)
    if (state === 'back' || state === 'stayed') return state
  }
}
