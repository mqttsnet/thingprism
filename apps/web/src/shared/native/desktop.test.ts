import { describe, expect, it, vi } from 'vitest'

import { onLock, onOpenPage, onSize, onTray } from './desktop'

/** As the shell does it (apps/desktop/src-tauri/src/window.rs); true: nobody took it. */
const say = (what: string, detail: unknown) => globalThis.dispatchEvent(new CustomEvent(`thingprism:${what}`, { detail, cancelable: true }))

describe('what the desktop app tells the page', () => {
  it('opens a page of ours, and says that it did', () => {
    const open = vi.fn()
    const stop = onOpenPage(open)
    expect(say('open', { path: '/settings/devices?join=x' })).toBe(false)
    expect(open).toHaveBeenCalledWith('/settings/devices?join=x')
    for (const path of ['//evil.example', 'https://evil.example', 1, undefined]) expect(say('open', { path })).toBe(true)
    expect(open).toHaveBeenCalledTimes(1)
    stop()
    expect(say('open', { path: '/' })).toBe(true)
  })

  it('hears a size from the menu, and nothing else', () => {
    const change = vi.fn()
    const stop = onSize(change)
    for (const how of ['larger', 'enormous', undefined, 'normal']) say('size', { change: how })
    stop()
    say('size', { change: 'smaller' })
    expect(change.mock.calls).toEqual([['larger'], ['normal']])
  })

  it('hears that it was locked and opened', () => {
    const change = vi.fn()
    const stop = onLock(change)
    say('lock', { locked: true })
    say('lock', { locked: false })
    stop()
    say('lock', { locked: true })
    expect(change.mock.calls).toEqual([[true], [false]])
  })

  it('knows an opened menu from a chosen row', () => {
    const handlers = { opened: vi.fn(), chosen: vi.fn() }
    const stop = onTray(handlers)
    say('tray', { opened: true })
    say('tray', { row: 'pool:1' })
    say('tray', null)
    stop()
    say('tray', { row: 'pool:2' })
    expect(handlers.opened).toHaveBeenCalledTimes(1)
    expect(handlers.chosen.mock.calls).toEqual([['pool:1']])
  })
})
