import { describe, expect, it } from 'vitest'

import { completeFeatures, enabled, featureOfPath, FEATURES } from './workspaceFeatures'

describe('workspace features', () => {
  it('knows the feature of each feature folder; shared folders belong to none', () => {
    expect(featureOfPath('../features/editor/routes.ts')).toBe('content')
    expect(featureOfPath('../features/agent/commands.ts')).toBe('ai')
    expect(featureOfPath('../features/channels/routes.ts')).toBe('accounts')
    expect(featureOfPath('../features/insights/routes.ts')).toBe('publishing')
    expect(featureOfPath('../features/members/routes.ts')).toBeUndefined()
    expect(featureOfPath('../features/admin/routes.ts')).toBeUndefined()
  })

  it('treats unknown features as all on', () => {
    expect(enabled('ai', undefined)).toBe(true)
    expect(enabled(undefined, [])).toBe(true)
    expect(enabled('ai', ['content'])).toBe(false)
  })

  it('keeps a plan whole: turning a feature on brings what it needs, off takes what needs it', () => {
    expect(completeFeatures([], 'publishing', true)).toEqual(['content', 'accounts', 'publishing'])
    expect(completeFeatures(['content'], 'ai', true)).toEqual(['content', 'ai'])
    expect(completeFeatures(['content', 'ai', 'accounts', 'publishing'], 'content', false)).toEqual(['accounts'])
    expect(completeFeatures(['content', 'ai', 'accounts', 'publishing'], 'ai', false)).toEqual([
      'content',
      'accounts',
      'publishing',
    ])
  })

  it('lists every feature the server knows', () => {
    expect(FEATURES.map((f) => f.key)).toEqual(['content', 'ai', 'accounts', 'publishing'])
  })
})
