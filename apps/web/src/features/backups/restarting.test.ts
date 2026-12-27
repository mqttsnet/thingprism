import { expect, it } from 'vitest'

import { next, type ServerState } from './restarting'

function after(...looks: boolean[]): ServerState {
  return looks.reduce<ServerState>((state, answers, i) => next(state, answers, i), 'leaving')
}

it('knows the server is back only after it was away', () => {
  expect(after(true, true)).toBe('leaving')
  expect(after(true, false, false)).toBe('away')
  expect(after(true, false, false, true)).toBe('back')
  expect(after(false, true, true)).toBe('back')
})

it('says when it never went', () => {
  expect(after(...Array<boolean>(21).fill(true))).toBe('stayed')
})
