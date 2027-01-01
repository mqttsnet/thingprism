import { describe, expect, it } from 'vitest'

import { ApiError } from './client'
import { linesOf } from './lines'

const bytes = (text: string, size: number) =>
  new ReadableStream<Uint8Array>({
    start(controller) {
      const all = new TextEncoder().encode(text)
      for (let at = 0; at < all.length; at += size) controller.enqueue(all.slice(at, at + size))
      controller.close()
    },
  })
const answer = (data: unknown, status = 200, error?: unknown) => Promise.resolve({ data, error, response: new Response(null, { status }) })

async function all(request: Parameters<typeof linesOf>[0]) {
  const found: unknown[] = []
  for await (const line of linesOf(request)) found.push(line)
  return found
}

describe('an answer line by line', () => {
  it('is read however it was cut', async () => {
    for (const size of [1, 4, 7, 1000]) {
      expect(await all(answer(bytes('{"a":"能聊天"}\n{"b":2}\n\n{"c":3}', size)))).toEqual([{ a: '能聊天' }, { b: 2 }, { c: 3 }])
    }
    expect(await all(answer(bytes('', 1)))).toEqual([])
  })

  it('may be a refusal', async () => {
    const refused = all(answer(undefined, 403, { error: { code: 'forbidden', message: '不行' } }))
    await expect(refused).rejects.toBeInstanceOf(ApiError)
    await expect(refused).rejects.toMatchObject({ status: 403, code: 'forbidden' })
  })
})
