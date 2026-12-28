import { afterEach, describe, expect, it, vi } from 'vitest'
import { effectScope, nextTick, reactive } from 'vue'

import type { Instance } from '@/features/instances/api'
import { api } from '@/shared/api/client'

import { useSaidSomething } from './lastWords'

afterEach(() => void vi.restoreAllMocks())
const settle = () => new Promise((resolve) => setTimeout(resolve, 5))

describe('a window that did not open', () => {
  it('is asked for its last words once for each failed start, and only then', async () => {
    const answers = ['Error: no such model', null]
    const asked = vi.spyOn(api, 'GET').mockImplementation(() => Promise.resolve({ data: { text: answers.shift() ?? null }, response: new Response() }) as never)
    const window = reactive({ id: 'w', state: 'running', trace_id: 'a' }) as unknown as Instance
    const scope = effectScope()
    const said = scope.run(() => useSaidSomething(() => 'ws', () => window))!
    await settle()
    expect(asked).not.toHaveBeenCalled()
    window.state = 'failed'
    await settle()
    expect(said.value).toBe(true)
    window.trace_id = 'b'
    await nextTick()
    expect(said.value).toBe(false)
    await settle()
    expect([said.value, asked.mock.calls.length]).toEqual([false, 2])
    scope.stop()
  })
})
