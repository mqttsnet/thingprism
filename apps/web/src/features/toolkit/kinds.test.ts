import { describe, expect, it } from 'vitest'

import type { Provider } from '@/features/accounts/vendors'
import { applyLanguage } from '@/shared/i18n/text'

import type { ToolkitItem } from './api'
import { costOf, mayChange, maySignIn, originText, toolsFor } from './kinds'

const provider = (id: string, ...supports: string[]) => ({ id, supports }) as unknown as Provider
const item = (enabled_for: string[], fields: Partial<ToolkitItem> = {}) => ({ enabled_for, status: 'ok', tokens: 0, ...fields }) as unknown as ToolkitItem

describe('the columns of the toolkit', () => {
  const providers = [provider('a', 'skills', 'mcp'), provider('b', 'mcp'), provider('c', 'skills'), provider('d')]

  it('are the tools somebody uses, or that have something already', () => {
    expect(toolsFor('skill', providers, [], new Set(['a', 'b'])).map((p) => p.id)).toEqual(['a'])
    expect(toolsFor('skill', providers, [item(['c'])], new Set(['a'])).map((p) => p.id)).toEqual(['a', 'c'])
  })

  it('are all that could take it while nobody uses any', () => {
    expect(toolsFor('mcp', providers, [], new Set()).map((p) => p.id)).toEqual(['a', 'b'])
  })
})

describe('what it costs', () => {
  it('counts only what is switched on and answers', () => {
    expect(costOf([item(['a'], { tokens: 900 }), item([], { tokens: 5000 }), item(['a'], { tokens: 300, status: 'needs_login' }), item(['a'], { tokens: null })])).toBe(900)
  })
})

describe('where it comes from', () => {
  it('is said in the interface language, except names', () => {
    applyLanguage('en')
    expect(originText({ code: 'own', text: '自己添加' })).toBe('Added by you')
    expect(originText({ code: 'cc_switch', text: 'CC Switch' })).toBe('CC Switch')
  })
})

describe('who may change an entry', () => {
  const member = { edit: true, share: false }
  const admin = { edit: true, share: true }

  it('is the member for what is on a computer, and an admin for what everybody has', () => {
    expect(mayChange({ on_device: true }, member)).toBe(true)
    expect(mayChange({ on_device: false }, member)).toBe(false)
    expect(mayChange({ on_device: false }, admin)).toBe(true)
  })

  it('signs in for others only as an admin, also where the gateway gives it to others', () => {
    expect(maySignIn({ on_device: true, public: false }, member)).toBe(true)
    expect(maySignIn({ on_device: true, public: true }, member)).toBe(false)
    expect(maySignIn({ on_device: false, public: false }, admin)).toBe(true)
  })
})
