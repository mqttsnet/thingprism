import { mount } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { nextTick } from 'vue'

import { usePreferences } from '@/app/preferences'

import type { ModelChoice } from '../models'
import ModelList from './ModelList.vue'

vi.mock('../makers', () => ({ useMakers: () => ({ nameOf: (id: string) => id, iconOf: () => undefined }) }))

const models: ModelChoice[] = [
  ...['gpt-6.3', 'gpt-6.2', 'gpt-4o'].map((name) => ({ name, maker: 'openai' })),
  ...['claude-opus-5', 'claude-opus-4-5', 'claude-sonnet-5'].map((name) => ({ name, maker: 'anthropic' })),
  ...['step-5', 'mimo-v2', 'ergo-1'].map((name) => ({ name, maker: null })),
]

describe('the list of models', () => {
  beforeEach(() => setActivePinia(createPinia()))

  const show = (props: Record<string, unknown> = {}) => mount(ModelList, { props: { models, label: 'Model', ...props } })
  const names = (list: ReturnType<typeof show>) => list.findAll('[role=option] .name').map((row) => row.text())
  const press = (list: ReturnType<typeof show>, key: string) => list.get('input').trigger('keydown', { key })

  it('is used with the keys alone', async () => {
    const list = show()
    await list.get('input').setValue('opus')
    expect(names(list)).toEqual(['claude-opus-5', 'claude-opus-4-5'])
    await press(list, 'ArrowDown')
    expect(list.get('input').attributes('aria-activedescendant')).toBe(list.findAll('[role=option]')[1]!.attributes('id'))
    await press(list, 'Enter')
    expect(list.emitted('choose')).toEqual([['claude-opus-4-5']])
  })

  it('is narrowed down to one maker, and the counts are of what is found', async () => {
    const list = show()
    const pill = (words: string) => list.findAll('[aria-pressed]').find((p) => p.text().startsWith(words))!
    await pill('anthropic').trigger('click')
    expect(names(list)).toEqual(['claude-sonnet-5', 'claude-opus-5', 'claude-opus-4-5'])
    await list.get('input').setValue('sonnet')
    expect(pill('anthropic').text()).toContain('1')
    expect(list.findAll('[aria-pressed]').some((p) => p.text().startsWith('openai'))).toBe(false)
  })

  it('takes a name it does not know only where it may', async () => {
    const [free, strict] = [show({ free: true }), show()]
    for (const list of [free, strict]) await list.get('input').setValue('my-own-model')
    expect(free.findAll('[role=option]')).toHaveLength(1)
    await press(free, 'Enter')
    expect(free.emitted('choose')).toEqual([['my-own-model']])
    await press(strict, 'Enter')
    expect(strict.findAll('[role=option]')).toHaveLength(0)
    expect(strict.emitted('choose')).toBeUndefined()
  })

  it('has the last ones first, and begins at the chosen one', async () => {
    usePreferences().recentModels = 'step-5\ngone-since'
    const list = show({ recent: true, chosen: 'gpt-6.2' })
    expect(names(list)[0]).toBe('step-5')
    ;(list.vm as unknown as { begin: () => void }).begin()
    await nextTick()
    expect(list.get('.active .name').text()).toBe('gpt-6.2')
  })

  it('takes everything that is found in one go, where several can be chosen', async () => {
    const list = show({ chosen: new Set(['claude-opus-5']) })
    expect(list.find('.all').exists()).toBe(false)
    await list.get('input').setValue('claude')
    await list.get('.all').trigger('click')
    expect(list.emitted('all')).toEqual([[['claude-sonnet-5', 'claude-opus-4-5']]])
    expect(list.findAll('[aria-selected=true]')).toHaveLength(1)
  })
})
