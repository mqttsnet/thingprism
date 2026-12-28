import { createHmac } from 'node:crypto'

import { expect } from '@playwright/test'

function base32(secret: string): Buffer {
  const alphabet = 'ABCDEFGHIJKLMNOPQRSTUVWXYZ234567'
  let bits = ''
  for (const char of secret.replace(/=+$/, '').toUpperCase()) bits += alphabet.indexOf(char).toString(2).padStart(5, '0')
  return Buffer.from(bits.match(/.{8}/g)!.map((byte) => parseInt(byte, 2)))
}

function codeAt(secret: string, step: number): string {
  const counter = Buffer.alloc(8)
  counter.writeBigUInt64BE(BigInt(step))
  const mac = createHmac('sha1', base32(secret)).update(counter).digest()
  const offset = mac[19]! & 0xf
  return String((mac.readUInt32BE(offset) & 0x7fffffff) % 1_000_000).padStart(6, '0')
}

const stepNow = () => Math.floor(Date.now() / 30_000)

/** The authenticator, remembering the last step used: the server takes each step only once. */
export class Authenticator {
  private used = 0
  constructor(readonly secret: string) {}

  /** A code the server will take now: the current step, or the next one (within its window). */
  async next(): Promise<string> {
    await expect.poll(() => this.used <= stepNow(), { timeout: 40_000 }).toBe(true)
    this.used = Math.max(this.used + 1, stepNow())
    return codeAt(this.secret, this.used)
  }

  /** A six-digit code that is wrong at every step the server would accept now. */
  wrong(): string {
    const valid = new Set([-1, 0, 1, 2].map((d) => codeAt(this.secret, stepNow() + d)))
    let n = 0
    while (valid.has(String(n).padStart(6, '0'))) n += 1
    return String(n).padStart(6, '0')
  }
}
