import { describe, expect, it } from 'vitest'

import { LEAST_PASSWORD, newPasswordProblem } from './newPassword'

const good = 'x'.repeat(LEAST_PASSWORD)

describe('a new password, entered twice', () => {
  it('says nothing before there is something to say', () => {
    expect(newPasswordProblem('', '')).toBe('')
    expect(newPasswordProblem(good, '')).toBe('')
  })

  it('has to be long enough', () => {
    expect(newPasswordProblem('short', '')).toContain(String(LEAST_PASSWORD))
    expect(newPasswordProblem('short', 'short')).toContain(String(LEAST_PASSWORD))
  })

  it('has to be the same twice', () => {
    expect(newPasswordProblem(good, `${good}y`)).not.toBe('')
    expect(newPasswordProblem(good, good)).toBe('')
  })
})
