import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { effectScope } from 'vue'

import { inDesktopShell, useDesktopUpdater, type DesktopUpdateState } from './desktopUpdater'

function state(change: Partial<DesktopUpdateState> = {}): DesktopUpdateState {
  return {
    unsupported: null,
    installer: 'appimage',
    currentVersion: '0.0.5',
    phase: 'idle',
    version: null,
    downloaded: 0,
    total: null,
    error: null,
    ...change,
  }
}

/** A desktop shell whose commands answer from `answers`, in order per command. */
function shell(answers: Record<string, DesktopUpdateState[]>) {
  const invoke = vi.fn(async (command: string) => {
    const queue = answers[command]
    if (!queue) throw new Error(`Command ${command} not allowed`)
    return queue.length > 1 ? queue.shift() : queue[0]
  })
  vi.stubGlobal('__TAURI_INTERNALS__', { invoke })
  return invoke
}

function updater() {
  const scope = effectScope()
  const result = scope.run(() => useDesktopUpdater())!
  return { ...result, stop: () => scope.stop() }
}

describe('desktop updater', () => {
  beforeEach(() => vi.useFakeTimers())
  afterEach(() => {
    vi.useRealTimers()
    vi.unstubAllGlobals()
  })

  it('is only there in the desktop shell', async () => {
    expect(inDesktopShell()).toBe(false)
    const { prepare, state: current, inApp } = updater()
    await prepare('0.0.6')
    expect(current.value).toBeNull()
    expect(inApp('0.0.6')).toBe(false)
    shell({})
    expect(inDesktopShell()).toBe(true)
  })

  it('checks for the version the dialog offers, and installs exactly that one', async () => {
    const invoke = shell({
      update_state: [state()],
      update_check: [state({ phase: 'available', version: '0.0.6' })],
    })
    const { prepare, inApp } = updater()
    await prepare('0.0.6')
    expect(invoke.mock.calls.map(([command]) => command)).toEqual(['update_state', 'update_check'])
    expect(inApp('0.0.6')).toBe(true)
    // The server offers a preview release the update manifest does not have: use the installers.
    expect(inApp('0.0.7-rc.1')).toBe(false)
  })

  it('does not check again while the shell downloads, and follows the download', async () => {
    const invoke = shell({
      update_state: [
        state({ phase: 'downloading', version: '0.0.6', downloaded: 10, total: 100 }),
        state({ phase: 'downloading', version: '0.0.6', downloaded: 60, total: 100 }),
        state({ phase: 'ready', version: '0.0.6', downloaded: 100, total: 100 }),
      ],
    })
    const { prepare, state: current, stop } = updater()
    await prepare('0.0.6')
    expect(current.value?.downloaded).toBe(10)
    await vi.advanceTimersByTimeAsync(300)
    expect(current.value?.downloaded).toBe(60)
    await vi.advanceTimersByTimeAsync(300)
    expect(current.value?.phase).toBe('ready')
    const calls = invoke.mock.calls.length
    await vi.advanceTimersByTimeAsync(3000)
    expect(invoke.mock.calls.length).toBe(calls) // done: no more polling
    expect(invoke.mock.calls.some(([command]) => command === 'update_check')).toBe(false)
    stop()
  })

  it('leaves a copy that cannot update itself to the installers', async () => {
    const invoke = shell({ update_state: [state({ unsupported: 'package-manager', installer: 'deb' })] })
    const { prepare, inApp, supported } = updater()
    await prepare('0.0.6')
    expect(invoke).toHaveBeenCalledTimes(1)
    expect(supported.value).toBe(false)
    expect(inApp('0.0.6')).toBe(false)
  })

  it('treats an older desktop app without the commands as having no in-app updates', async () => {
    shell({})
    const { prepare, refused, state: current } = updater()
    await prepare('0.0.6')
    expect(refused.value).toBe(true)
    expect(current.value).toBeNull()
  })

  it('reports a failed install, which leaves the current version running', async () => {
    shell({
      update_install: [
        state({ phase: 'ready', version: '0.0.6', error: { stage: 'install', message: 'disk full' } }),
      ],
    })
    const { install } = updater()
    const after = await install()
    expect(after?.error).toEqual({ stage: 'install', message: 'disk full' })
  })
})
