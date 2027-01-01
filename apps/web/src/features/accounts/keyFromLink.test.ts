import { mount } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { nextTick } from 'vue'

import { currentToast } from '@/shared/ui/toast'

import KeyFromLink from './KeyFromLink'
import { useSignInFlow } from './signInFlow'

const shell = vi.hoisted(() => ({ link: null as string | null, locked: false, may: true, known: null as string | null }))
const readOffer = vi.hoisted(() => vi.fn())
vi.mock('./api', () => ({ useAccountApi: () => ({ readOffer }) }))
vi.mock('@/app/useWorkspace', () => ({ useWorkspace: () => ({ allowed: () => shell.may }) }))
vi.mock('@/shared/native/platform', () => ({
  currentShell: () => 'desktop',
  invokeDesktop: async () => {
    if (shell.locked) return null
    const { link } = shell
    shell.link = null
    return link
  },
}))

const LINK = 'thingprism://add?name=ThingRoute&url=https%3A%2F%2Fthingroute.com#key=sk-canary'
const settle = async () => {
  for (let i = 0; i < 6; i++) await nextTick()
}
const tell = (what: string, detail = {}) => globalThis.dispatchEvent(new CustomEvent(`thingprism:${what}`, { detail }))

describe('an API key that a page in the browser offers', () => {
  beforeEach(() => {
    setActivePinia(createPinia())
    Object.assign(shell, { link: null, locked: false, may: true, known: null })
    currentToast.value = null
    readOffer.mockReset().mockImplementation(async () => ({ provider: 'thingroute', base_url: null, host: 'thingroute.com', options: { speaks: 'auto' }, known: shell.known }))
  })

  it('opens the form, filled in, and adds nothing by itself', async () => {
    shell.link = LINK // the app was started by it
    const page = mount(KeyFromLink)
    await settle()
    expect(readOffer).toHaveBeenCalledWith({ address: 'https://thingroute.com', format: 'auto', api_key: 'sk-canary' })
    expect(useSignInFlow().request).toMatchObject({ kind: 'add', use: 'gateway', offer: { name: 'ThingRoute', host: 'thingroute.com', key: 'sk-canary', baseUrl: '' } })
    page.unmount()
  })

  it('waits for the lock, and for a form that is open', async () => {
    const page = mount(KeyFromLink)
    const flow = useSignInFlow()
    flow.open({ kind: 'add' })
    Object.assign(shell, { link: LINK, locked: true })
    tell('link')
    await settle()
    expect(readOffer).not.toHaveBeenCalled()
    shell.locked = false
    tell('lock', { locked: false })
    await settle()
    expect(flow.request).toEqual({ kind: 'add' })
    flow.close()
    await settle()
    expect(flow.request).toMatchObject({ offer: { host: 'thingroute.com' } })
    page.unmount()
  })

  it('says why not', async () => {
    const page = mount(KeyFromLink)
    const say = async (change: Partial<typeof shell>) => {
      Object.assign(shell, { may: true, known: null }, change)
      tell('link')
      await settle()
      return currentToast.value?.text
    }
    expect(await say({ link: 'thingprism://add' })).toContain('不完整或者太长')
    expect(await say({ link: LINK.replace('thingroute.com', '192.168.1.2') })).toContain('地址不能用')
    expect(await say({ link: LINK, may: false })).toContain('不能添加 API Key')
    expect(await say({ link: LINK, known: '主力' })).toBe('「主力」用的就是这个 Key，已经在列表里了')
    expect(useSignInFlow().request).toBeNull()
    page.unmount()
  })
})
