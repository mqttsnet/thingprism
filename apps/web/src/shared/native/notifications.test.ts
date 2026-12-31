import { afterEach, describe, expect, it, vi } from 'vitest'

import { systemNotifications, type NoticeClick } from './notifications'
import { currentShell } from './platform'

class FakeNotification {
  static permission: NotificationPermission = 'default'
  static requestPermission = vi.fn(async () => 'granted' as NotificationPermission)
  static shown: FakeNotification[] = []
  onclick: (() => void) | null = null
  onclose: (() => void) | null = null
  closed = false
  constructor(
    readonly title: string,
    readonly options?: NotificationOptions,
  ) {
    FakeNotification.shown.push(this)
  }
  close() {
    this.closed = true
    this.onclose?.()
  }
}

function install(secure: boolean) {
  vi.stubGlobal('Notification', FakeNotification)
  vi.stubGlobal('isSecureContext', secure)
}

function desktop(answers: Record<string, unknown>) {
  const invoke = vi.fn(async (command: string) => {
    if (!(command in answers)) throw new Error(`${command} not allowed`)
    return answers[command]
  })
  vi.stubGlobal('__TAURI_INTERNALS__', { invoke })
  return invoke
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

  it('go out only once allowed, silent unless a sound is wanted', async () => {
    install(true)
    expect(await systemNotifications.show({ id: 'n0', title: '代理连不上' })).toBe(false)

    expect(await systemNotifications.request()).toBe('granted')
    FakeNotification.permission = 'granted'
    expect(await systemNotifications.show({ id: 'n1', title: '代理连不上', body: '2 个账号已暂停' })).toBe(true)
    expect(await systemNotifications.show({ id: 'n2', title: '等你批准', sound: true })).toBe(true)

    expect(FakeNotification.shown.map((n) => [n.title, n.options])).toEqual([
      ['代理连不上', { body: '2 个账号已暂停', tag: 'n1', icon: '/favicon.svg', silent: true }],
      ['等你批准', { body: '', tag: 'n2', icon: '/favicon.svg', silent: false }],
    ])
  })

  it('say in a browser whose it is beside the name, and never come up a second time quietly', async () => {
    install(true)
    FakeNotification.permission = 'granted'
    await systemNotifications.show({ id: 'n1', title: '公司', subtitle: 'OpenAI', body: '还剩 12%', buttons: [{ id: 'look', label: '去看看' }] })
    expect(FakeNotification.shown.map((n) => n.title)).toEqual(['公司 · OpenAI'])
    await systemNotifications.show({ id: 'n1', title: '额度快用完', quiet: true })
    expect(FakeNotification.shown.map((n) => [n.title, n.closed])).toEqual([['公司 · OpenAI', true]])
  })

  it('are taken back, and say what was clicked', async () => {
    install(true)
    FakeNotification.permission = 'granted'
    vi.stubGlobal('focus', vi.fn())
    const clicks: NoticeClick[] = []
    const stop = systemNotifications.onClick((click) => clicks.push(click))
    await systemNotifications.show({ id: 'n1', title: '一', link: '/w/1/proxies' })
    await systemNotifications.show({ id: 'n2', title: '二' })
    systemNotifications.close(['n2', 'unknown'])
    expect(FakeNotification.shown.map((n) => n.closed)).toEqual([false, true])
    FakeNotification.shown[0]!.onclick?.()
    expect(clicks).toEqual([{ id: 'n1', link: '/w/1/proxies', matter: '' }])
    stop()
    FakeNotification.shown[0]!.onclick?.()
    expect(clicks).toHaveLength(1)
  })

  it('go through the shell in the desktop app, whatever the page address', async () => {
    install(false)
    const clicked: unknown[] = [{ id: 'n0', link: '/w/1/accounts' }]
    const answers: Record<string, unknown> = {
      notice_permission: 'granted',
      notice_show: null,
      notice_close: null,
      get notice_clicked() {
        return clicked.shift() ?? null
      },
      'plugin:window|set_badge_count': null,
    }
    const invoke = desktop(answers)
    expect(systemNotifications.support()).toBe('supported')
    expect(await systemNotifications.show({ id: 'n1', title: '等你批准', sound: true, link: '/w/1/work' })).toBe(true)
    const plain = { subtitle: '', body: '', matter: '', thread: '', buttons: [], picture: [], quiet: false }
    expect(invoke).toHaveBeenCalledWith('notice_show', { notice: { ...plain, id: 'n1', title: '等你批准', sound: true, link: '/w/1/work' } })
    const full = { subtitle: 'OpenAI', body: '还剩 12%', sound: false, link: '', matter: 'switch:p', thread: 'a', buttons: [{ id: 'accept_switch', label: '换成「个人」' }], quiet: true }
    await systemNotifications.show({ id: 'n2', title: '公司', ...full, picture: new Blob([new Uint8Array([137, 80, 78, 71])]) })
    expect(invoke).toHaveBeenCalledWith('notice_show', { notice: { ...full, id: 'n2', title: '公司', picture: [137, 80, 78, 71] } })
    expect(FakeNotification.shown).toEqual([])
    systemNotifications.close(['n1'])
    expect(invoke).toHaveBeenCalledWith('notice_close', { ids: ['n1'] })
    await systemNotifications.setBadge(3)
    expect(invoke).toHaveBeenCalledWith('plugin:window|set_badge_count', { label: 'main', value: 3 })

    // One click started the app, the next comes while it runs.
    const clicks: string[] = []
    const stop = systemNotifications.onClick((click) => clicks.push(click.link))
    await vi.waitFor(() => expect(clicks).toEqual(['/w/1/accounts']))
    // Two at once, before the page got to it.
    clicked.push({ id: 'n1', link: '/w/1/work' }, { id: 'n2', link: '/w/1/pools', button: 'accept_switch' })
    dispatchEvent(new Event('thingprism:notice'))
    await vi.waitFor(() => expect(clicks).toEqual(['/w/1/accounts', '/w/1/work', '/w/1/pools']))
    dispatchEvent(new Event('thingprism:notice')) // another page took it
    await new Promise((resolve) => setTimeout(resolve))
    expect(clicks).toHaveLength(3)
    stop()
  })

  it('say when the system refuses this copy of the app', async () => {
    desktop({ notice_permission: 'refused' })
    expect(await systemNotifications.permission()).toBe('refused')
    expect(await systemNotifications.show({ id: 'n', title: 'x' })).toBe(false)
    desktop({}) // a shell without these commands
    expect(await systemNotifications.permission()).toBe('default')
  })

  it('are not offered in the phone apps yet, even where the web view has the API', async () => {
    install(true)
    vi.stubGlobal('navigator', { userAgent: 'Mozilla/5.0 (iPhone) AppleWebKit/605.1.15 ThingPrismApp' })
    FakeNotification.permission = 'granted'

    expect(currentShell()).toBe('mobile')
    expect(systemNotifications.support()).toBe('unsupported')
    expect(await systemNotifications.permission()).toBe('default')
    expect(await systemNotifications.request()).toBe('default')
  })
})
