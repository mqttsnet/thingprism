import { describe, expect, it } from 'vitest'

import { completeFeatures, enabled, featureOfPath, FEATURES } from './workspaceFeatures'

describe('workspace features', () => {
  it('knows the feature of each feature folder; shared folders belong to none', () => {
    expect(featureOfPath('../features/accounts/routes.ts')).toBe('accounts')
    expect(featureOfPath('../features/toolkit/search.ts')).toBe('accounts')
    expect(featureOfPath('../features/gateway/routes.ts')).toBe('gateway')
    expect(featureOfPath('../features/team/routes.ts')).toBeUndefined()
    expect(featureOfPath('../features/admin/routes.ts')).toBeUndefined()
  })

  it('treats unknown features as all on', () => {
    expect(enabled('gateway', undefined)).toBe(true)
    expect(enabled(undefined, [])).toBe(true)
    expect(enabled('gateway', ['accounts'])).toBe(false)
  })

  it('keeps a plan whole: turning a feature on brings what it needs, off takes what needs it', () => {
    expect(completeFeatures([], 'gateway', true)).toEqual(['accounts', 'gateway'])
    expect(completeFeatures(['accounts', 'gateway'], 'accounts', false)).toEqual([])
    expect(completeFeatures(['accounts', 'gateway'], 'gateway', false)).toEqual(['accounts'])
  })

  it('lists every feature the server knows', () => {
    expect(FEATURES.map((f) => f.key)).toEqual(['accounts', 'gateway'])
  })
})
