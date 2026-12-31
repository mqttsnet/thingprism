import { describe, expect, it } from 'vitest'

import { byReason, chosenRows, serviceKey, type LeftOut, type Place, type Service } from './ccSwitch'

const service = (name: string, rows: string[], known = false): Service => ({
  name,
  rows,
  known,
  provider: 'x',
  base_url: null,
  speaks: [],
  key_hint: '…1234',
  tools: [],
  own_proxy: false,
})
const place = (id: string, services: Service[]): Place => ({ device: { id, name: id }, services, leftOut: [] })
const left = (name: string, code: string): LeftOut => ({ name, reason: { code, text: code } })

describe('what is taken over from CC Switch', () => {
  const both = service('Relay', ['a/1', 'b/1'])
  const laptop = place('laptop', [both, service('There already', ['a/2'], true)])
  const places = [laptop, place('study', [service('Relay', ['a/1', 'b/1'])])]

  it('is all that is not here yet, asked for on the computer that has it', () => {
    expect(chosenRows(places, new Set())).toEqual([
      { device: 'laptop', rows: ['a/1', 'b/1'], count: 1 },
      { device: 'study', rows: ['a/1', 'b/1'], count: 1 },
    ])
  })

  it('is less what somebody took out, on that computer only', () => {
    expect(chosenRows(places, new Set([serviceKey(laptop, both)])).map((c) => c.device)).toEqual(['study'])
  })

  it('says each reason once', () => {
    const found = byReason([left('Official', 'sign-in'), left('Empty', 'no key'), left('Other', 'sign-in'), left('Official', 'sign-in'), left('', 'changed')])
    expect(found).toEqual([
      { reason: 'sign-in', names: ['Official', 'Other'] },
      { reason: 'no key', names: ['Empty'] },
      { reason: 'changed', names: [] },
    ])
  })
})
