/**
 * The pairing link a phone scans: `thingprism://pair?server=<address>&code=<code>`. The mobile app
 * (apps/mobile) opens it from its camera, from the system camera (the `thingprism` scheme) or
 * pasted into its address field, then opens `<address>/m/pair?code=<code>` in its web view.
 */
export function pairingLink(server: string, code: string): string {
  const query = new URLSearchParams({ server: server.replace(/\/+$/, ''), code })
  return `thingprism://pair?${query.toString()}`
}

/** Seconds left until `expiresAt`, never below 0. */
export function secondsLeft(expiresAt: string, now = Date.now()): number {
  return Math.max(0, Math.round((new Date(expiresAt).getTime() - now) / 1000))
}

/** 「9:05」 */
export function countdown(seconds: number): string {
  return `${Math.floor(seconds / 60)}:${String(seconds % 60).padStart(2, '0')}`
}
