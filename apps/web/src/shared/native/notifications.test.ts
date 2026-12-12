import { afterEach, describe, expect, it, vi } from 'vitest'

import { systemNotifications } from './notifications'
import { currentShell } from './platform'

class FakeNotification {
  static permission: NotificationPermission = 'default'
  static requestPermission = vi.fn(async () => 'granted' as NotificationPermission)
  static shown: { title: string; options?: NotificationOptions }[] = []
  onclick: (() => void) | null = null
  constructor(
    readonly title: string,
    readonly options?: NotificationOptions,
  ) {
    FakeNotification.shown.push({ title, options })
  }
  close() {}
}

function install(secure: boolean, desktop = false) {
  vi.stubGlobal('Notification', FakeNotification)
  vi.stubGlobal('isSecureContext', secure)
  if (desktop) vi.stubGlobal('__TAURI_INTERNALS__', { invoke: vi.fn(async () => null) })
}

describe('system notifications', () => {
  afterEach(() => {
    vi.unstubAllGlobals()
    FakeNotification.permission = 'default'
    FakeNotification.shown = []
  })

  it('need HTTPS or localhost in a browser', () => {
    install(false)
    expect(currentShell()).toBe('browser')
    expect(systemNotifications.support()).toBe('insecure')
    install(true)
    expect(systemNotifications.support()).toBe('supported')
  })

  it('go out only once allowed', async () => {
    install(true)
    expect(systemNotifications.show({ title: '发布失败' })).toBe(false)

    FakeNotification.permission = 'granted'
    expect(await systemNotifications.request()).toBe('granted')
    expect(systemNotifications.show({ title: '发布失败', body: '小红书 · 登录已失效', tag: 'n1' })).toBe(true)

    expect(FakeNotification.shown).toEqual([
      { title: '发布失败', options: { body: '小红书 · 登录已失效', tag: 'n1', icon: '/favicon.svg' } },
    ])
  })

  it('use the system in the desktop app, whatever the page address', async () => {
    install(false, true)
    FakeNotification.permission = 'granted'

    expect(currentShell()).toBe('desktop')
    expect(systemNotifications.support()).toBe('supported')
    systemNotifications.show({ title: '账号需要重新登录', tag: 'n2' })
    await systemNotifications.setBadge(3)

    // The desktop plugin takes only what it understands: no tag or icon.
    expect(FakeNotification.shown).toEqual([{ title: '账号需要重新登录', options: { body: undefined } }])
    const tauri = (globalThis as unknown as { __TAURI_INTERNALS__: { invoke: ReturnType<typeof vi.fn> } }).__TAURI_INTERNALS__
    expect(tauri.invoke).toHaveBeenCalledWith('plugin:window|set_badge_count', { label: 'main', value: 3 })
  })

  it('are not offered in the phone apps yet, even where the web view has the API', async () => {
    install(true)
    vi.stubGlobal('navigator', { userAgent: 'Mozilla/5.0 (iPhone) AppleWebKit/605.1.15 ThingPrismApp' })
    FakeNotification.permission = 'granted'

    expect(currentShell()).toBe('mobile')
    expect(systemNotifications.support()).toBe('unsupported')
    expect(systemNotifications.permission()).toBe('default')
    expect(await systemNotifications.request()).toBe('default')
  })
})
