import { describe, expect, it } from 'vitest'

import { cheapest } from './keyTest'

describe('trying a key', () => {
  it('asks a model that costs little, unless another is chosen', () => {
    expect(cheapest(['big-1', 'big-1-mini', 'big-2-mini'])).toBe('big-2-mini')
    expect(cheapest(['only'])).toBe('only')
    expect(cheapest(['gemini-4-argon', 'qwen4-35b-abliterated', 'gpt-5.4-mini']), 'whole words').toBe('gpt-5.4-mini')
    expect(cheapest([])).toBe('')
  })
})
