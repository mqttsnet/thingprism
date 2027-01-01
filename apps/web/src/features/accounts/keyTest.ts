import { defineStore } from 'pinia'
import { shallowRef } from 'vue'

/**
 * Trying a key can start on its account, on a member of a pool and on a model of the gateway. They all
 * open the same sheet, mounted once in the frame (./shell.ts).
 */
export type KeyTestRequest =
  /** One key; which model is asked is chosen in the sheet. */
  | { kind: 'account'; accountId: string; name: string }
  /** A model of the gateway, with whichever key would answer now. */
  | { kind: 'model'; name: string }

export const useKeyTest = defineStore('key-test', () => {
  const request = shallowRef<KeyTestRequest | null>(null)
  return {
    request,
    open: (next: KeyTestRequest) => (request.value = next),
    close: () => (request.value = null),
  }
})

const CHEAP = ['lite', 'nano', 'mini', 'flash', 'haiku', 'small', 'air', 'turbo']

/** One that is likely to cost little, by the words makers use for it (as `cheapest` on the server). */
export function cheapest(names: readonly string[]): string {
  for (const word of CHEAP) {
    const whole = new RegExp(`(?<![a-z])${word}(?![a-z])`, 'i') // "gemini" is no mini, "abliterated" no lite
    const fitting = names.filter((n) => whole.test(n)).sort()
    if (fitting.length) return fitting.at(-1)!
  }
  return names[0] ?? ''
}
