import { flushPromises, mount } from '@vue/test-utils'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { defineComponent, h, ref } from 'vue'
import { createMemoryHistory, createRouter } from 'vue-router'

import '@/app/i18n'
import { currentToast, dismissToast } from '@/shared/ui/toast'

import { usePointedOut } from './usePointedOut'

const seen: string[] = []

async function page(address: string, onServer: string[], loaded = true) {
  const router = createRouter({ history: createMemoryHistory(), routes: [{ path: '/', component: { template: '<div />' } }] })
  await router.push(address)
  const here = loaded ? onServer : undefined
  const data = ref<string[] | undefined>(here)
  const list = ref((here ?? []).map((id) => ({ id })))
  const load = (ids: string[]) => {
    data.value = ids
    list.value = ids.map((id) => ({ id }))
  }
  const refetch = vi.fn(async () => load(onServer))
  const show = vi.fn()
  let found!: ReturnType<typeof usePointedOut>
  const Host = defineComponent({
    setup() {
      found = usePointedOut({ data, refetch }, list, show)
      return () => list.value.map(({ id }) => h('div', { 'data-window': id }))
    },
  })
  mount(Host, { global: { plugins: [router] }, attachTo: document.body })
  await flushPromises()
  return { router, refetch, show, load, pointed: () => found.pointed.value }
}

describe('a link to one window', () => {
  beforeEach(() => {
    document.body.innerHTML = ''
    seen.length = 0
    dismissToast()
    Element.prototype.scrollIntoView = function (this: HTMLElement) {
      seen.push(this.dataset.window!)
    }
  })

  it('marks it and brings it into view, and does so again for the same link', async () => {
    const { router, show, pointed } = await page('/?id=b', ['a', 'b'])
    expect([pointed(), seen, router.currentRoute.value.query]).toEqual(['b', ['b'], {}])
    expect(show).toHaveBeenCalledTimes(1)
    await router.push('/?id=b')
    await flushPromises()
    expect(seen).toEqual(['b', 'b'])
  })

  it('waits for the list, and looks again for a window it does not know yet', async () => {
    const { load, pointed, refetch } = await page('/?id=b', ['a', 'b'], false)
    expect(pointed()).toBeNull()
    load(['a'])
    await flushPromises()
    expect(refetch).toHaveBeenCalledTimes(1)
    expect([pointed(), seen]).toEqual(['b', ['b']])
  })

  it('says quietly that it is gone', async () => {
    const { pointed, show } = await page('/?id=old"]', ['a'])
    expect([pointed(), seen, currentToast.value?.tone]).toEqual([null, [], 'plain'])
    expect(show).not.toHaveBeenCalled()
  })
})
