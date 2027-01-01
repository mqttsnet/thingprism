import { describe, expect, it } from 'vitest'

import { splitNames } from './modelNames'

describe('names of models typed by hand', () => {
  it('are read however they are separated', () => {
    expect(splitNames('one\n two ,three，four、one\n\n')).toEqual(['one', 'two', 'three', 'four'])
    expect(splitNames(' \n')).toEqual([])
  })

  it('keep what belongs to a name', () => {
    expect(splitNames('maker/my model:free')).toEqual(['maker/my model:free'])
  })
})
