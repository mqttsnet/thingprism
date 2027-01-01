import { describe, expect, it } from 'vitest'

import { groupModels, makersOf, recentModels, searchModels, withRecent, type ModelChoice } from './models'

const of = (maker: string | null, ...names: string[]): ModelChoice[] => names.map((name) => ({ name, maker }))
const all = [
  ...of('openai', 'gpt-4o', 'gpt-6.2-sol', 'gpt-6.3-astra', 'gpt-5.5'),
  ...of('anthropic', 'claude-opus-4-5', 'claude-opus-5-6', 'claude-sonnet-5-6'),
  ...of(null, 'step-5', 'mimo-v2.6-pro', 'ergo-1.0', 'hermes-5', 'kat-2'),
  { name: 'daily', alias_of: 'claude-opus-5-6', maker: 'anthropic' },
]
const names = (found: readonly ModelChoice[]) => found.map((m) => m.name)
const label = (id: string) => ({ anthropic: 'Claude', openai: 'OpenAI', other: '其他' })[id] ?? id

describe('choosing among many models', () => {
  it('counts them by maker, the unknown ones last however many they are', () => {
    expect(makersOf(all)).toEqual([
      { id: 'anthropic', count: 4 },
      { id: 'openai', count: 4 },
      { id: 'other', count: 5 },
    ])
  })

  it('finds a name however its parts are joined', () => {
    for (const query of ['opus 4.5', 'opus45', 'OPUS-4-5', 'claude opus 4 5']) expect(names(searchModels(all, query))).toEqual(['claude-opus-4-5'])
  })

  it('finds by the maker and by the model behind an alias', () => {
    expect(names(searchModels(all, 'openai', label))).toEqual(['gpt-6.3-astra', 'gpt-6.2-sol', 'gpt-5.5', 'gpt-4o'])
    expect(names(searchModels(all, 'opus 5', label))).toContain('daily')
    expect(names(searchModels(all, '其他', label))).toHaveLength(5)
  })

  it('has the nearest first, then the latest', () => {
    const some = of('openai', 'my-gpt-5', 'gpt-5-mini', 'gpt-5', 'gpt-5.5')
    expect(names(searchModels(some, 'gpt-5'))).toEqual(['gpt-5', 'gpt-5.5', 'gpt-5-mini', 'my-gpt-5'])
    expect(searchModels(all, 'nobody-has-it')).toEqual([])
    expect(searchModels(all, '  ')).toHaveLength(all.length)
  })

  it('groups them: what was named here, then maker by maker with the latest first', () => {
    const groups = groupModels(all)
    expect(groups.map((g) => g.id)).toEqual(['alias', 'openai', 'anthropic', 'other'])
    expect(names(groups[1]!.models)).toEqual(['gpt-6.3-astra', 'gpt-6.2-sol', 'gpt-5.5', 'gpt-4o'])
  })

  it('begins with the maker of the tool that will use it', () => {
    expect(groupModels(all, 'anthropic').map((g) => g.id)).toEqual(['alias', 'anthropic', 'openai', 'other'])
    expect(makersOf(all, 'openai').map((m) => m.id)).toEqual(['openai', 'anthropic', 'other'])
    expect(makersOf(all, 'nobody').map((m) => m.id)).toEqual(['anthropic', 'openai', 'other'])
  })

  it('has pictures and embeddings after those one talks with', () => {
    const [group] = groupModels([{ name: 'text-embedding-3', maker: 'openai', makes: 'embeddings' }, { name: 'gpt-4o', maker: 'openai' }])
    expect(names(group!.models)).toEqual(['gpt-4o', 'text-embedding-3'])
  })

  it('remembers the last few', () => {
    const kept = ['a', 'b', 'c', 'd', 'e', 'f', 'b'].reduce(withRecent, '')
    expect(recentModels(kept)).toEqual(['b', 'f', 'e', 'd', 'c'])
  })
})
