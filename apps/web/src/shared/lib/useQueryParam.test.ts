import { describe, expect, it, vi } from 'vitest'
import { createMemoryHistory, createRouter } from 'vue-router'
import { defineComponent } from 'vue'
import { flushPromises, mount } from '@vue/test-utils'

import { useQueryParam } from './useQueryParam'

async function makeHarness(initial = '/') {
  const router = createRouter({
    history: createMemoryHistory(),
    routes: [{ path: '/', component: { template: '<div />' } }],
  })
  await router.push(initial)
  await router.isReady()
  const replaceSpy = vi.spyOn(router, 'replace')

  let kind!: ReturnType<typeof useQueryParam<string>>
  let id!: ReturnType<typeof useQueryParam<string>>
  const Host = defineComponent({
    setup() {
      kind = useQueryParam('kind')
      id = useQueryParam('id')
      return () => null
    },
  })
  mount(Host, { global: { plugins: [router] } })
  return { router, replaceSpy, kind, id }
}

describe('useQueryParam', () => {
  it('merges same-tick writes to different params into a single router.replace', async () => {
    const { router, replaceSpy, kind, id } = await makeHarness('/?id=item-1')
    kind.value = 'mcp'
    id.value = null
    await flushPromises()

    expect(replaceSpy).toHaveBeenCalledTimes(1)
    expect(router.currentRoute.value.query).toEqual({ kind: 'mcp' })
    expect(kind.value).toBe('mcp')
    expect(id.value).toBeNull()
  })

  it('preserves a new kind even when clearing an already-empty id in the same tick', async () => {
    const { router, replaceSpy, kind, id } = await makeHarness('/')
    kind.value = 'rule'
    id.value = null
    await flushPromises()

    expect(replaceSpy).toHaveBeenCalledTimes(1)
    expect(router.currentRoute.value.query).toEqual({ kind: 'rule' })
    expect(kind.value).toBe('rule')
  })

  it('skips router.replace when the resulting query is unchanged', async () => {
    const { replaceSpy, kind, id } = await makeHarness('/')
    kind.value = null
    id.value = null
    await flushPromises()

    expect(replaceSpy).not.toHaveBeenCalled()
  })
})
