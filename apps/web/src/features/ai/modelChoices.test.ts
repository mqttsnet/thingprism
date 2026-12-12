import type { SelectGroupOption } from 'naive-ui'
import { describe, expect, it } from 'vitest'

import type { ModelChoice } from './api'
import { choiceKey, matchModel, modelOptions } from './modelChoices'

const choice = (provider_name: string, model: string, is_default = false): ModelChoice => ({
  provider_id: `id-${provider_name}`,
  provider_name,
  model,
  is_default,
})

describe('model options', () => {
  it('lists one service flat and marks the default', () => {
    const options = modelOptions([choice('A', 'gpt-x', true), choice('A', 'gpt-y')])
    expect(options).toEqual([
      { label: 'gpt-x（默认）', value: 'id-A|gpt-x', provider: 'A' },
      { label: 'gpt-y', value: 'id-A|gpt-y', provider: 'A' },
    ])
  })

  it('groups several services and can offer the workspace default first', () => {
    const options = modelOptions([choice('A', 'gpt-x', true), choice('B', 'claude-z')], '工作区默认模型')
    expect(options[0]).toEqual({ label: '工作区默认模型', value: '', provider: '' })
    const groups = options.slice(1) as SelectGroupOption[]
    expect(groups.map((g) => [g.label, (g.children ?? []).map((c) => c.value)])).toEqual([
      ['A', ['id-A|gpt-x']],
      ['B', ['id-B|claude-z']],
    ])
  })

  it('finds a model by its name or its service, ignoring case', () => {
    const option = { label: 'Claude-Sonnet', provider: 'ThingRoute' }
    expect(matchModel('sonnet', option)).toBe(true)
    expect(matchModel('thingroute', option)).toBe(true)
    expect(matchModel('gpt', option)).toBe(false)
    expect(matchModel('  ', option)).toBe(true)
  })

  it('keys a choice by service and model', () => {
    expect(choiceKey(choice('A', 'm'))).toBe('id-A|m')
  })
})
