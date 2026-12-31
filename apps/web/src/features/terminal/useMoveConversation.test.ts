import { describe, expect, it } from 'vitest'

import type { Conversation } from '@/features/instances/api'

import { moveOf } from './useMoveConversation'

const conversation = (id: string, move: { id: string; state: string } | null) => ({ id, move }) as Conversation

describe('a conversation on its way', () => {
  const list = [conversation('a', null), conversation('b', { id: 'm1', state: 'running' }), conversation('c', { id: 'm2', state: 'done' })]

  it('is found by the number of its move', () => {
    expect(moveOf(list, 'm2')?.state).toBe('done')
  })

  it('is not taken for one that has none, nor for a later attempt', () => {
    expect(moveOf(list, undefined)).toBeUndefined()
    expect(moveOf(list, 'm0')).toBeUndefined()
    expect(moveOf(undefined, 'm1')).toBeUndefined()
  })
})
