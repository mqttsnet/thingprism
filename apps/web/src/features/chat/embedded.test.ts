import { describe, expect, it, vi } from 'vitest'

import { createEmbedded, isValidBounds, nextZoom, rectangleOf, sameBounds, whyNot } from './embedded'

const AT = { x: 0, y: 0, width: 900, height: 640 }
const RESIZED = { x: 0, y: 0, width: 1080, height: 720 }

function shell(answers: Record<string, unknown> = {}) {
  const asked: string[] = []
  const calls: { command: string; args?: Record<string, unknown> }[] = []
  const invoke = async (command: string, args?: Record<string, unknown>) => {
    asked.push([command.replace('web_view_', ''), args?.id].filter(Boolean).join(' '))
    calls.push({ command, args })
    const answer = answers[command]
    if (answer instanceof Error) throw answer
    // The first answers last: order must not depend on how long each takes.
    await new Promise((done) => setTimeout(done, command === 'web_view_open' ? 5 : 0))
    return answer
  }
  return { asked, calls, views: createEmbedded(invoke, () => true) }
}

describe('pages inside the desktop app', () => {
  it('are not offered elsewhere, or where the shell does not know them', async () => {
    const browser = createEmbedded(async () => ({ native: true }), () => false)
    expect((await browser.support()).native).toBe(false)
    expect((await shell({ web_view_support: new Error('unknown command') }).views.support()).native).toBe(false)
    expect((await shell({ web_view_support: { native: true } }).views.support()).native).toBe(true)
  })

  it('do what was asked in the order it was asked', async () => {
    const { asked, views } = shell()
    for (const id of ['a', 'b']) views.heard({ type: 'state', id, loading: true })
    await Promise.all([views.show('a', AT), views.move('a', RESIZED), views.show('b', AT), views.move('b', RESIZED)])
    // By the time the first is open, the second is wanted.
    expect(asked).toEqual(['open a', 'hide a', 'bounds a', 'open b', 'show b', 'bounds b'])
  })

  it('are seen when something of them has come, and not white before', async () => {
    const { asked, views } = shell()
    await views.show('a', AT)
    expect([views.arrival('a'), asked]).toEqual(['waiting', ['open a', 'hide']])
    views.heard({ type: 'state', id: 'a', loading: true })
    await views.show('a', AT)
    expect([views.arrival('a'), asked.at(-1)]).toEqual(['here', 'show a'])
  })

  it('flips between loaded tabs in one zero-reflow show IPC and skips redundant calls', async () => {
    const { asked, calls, views } = shell()
    for (const id of ['a', 'b']) {
      views.heard({ type: 'state', id, loading: false })
      await views.show(id, AT)
    }
    asked.length = 0
    calls.length = 0
    // Re-showing the already visible tab at the same rectangle is a pure no-op (zero IPC).
    await views.show('b', AT)
    expect(asked).toEqual([])

    // Switching back to tab A at the same bounds sends a single show WITHOUT redundant bounds resize.
    views.leave('b')
    await views.show('a', AT)
    await new Promise((done) => setTimeout(done, 5))
    expect(asked).toEqual(['show a'])
    expect(calls[0]?.args).toEqual({ id: 'a' })

    // Switching to tab B after a window resize passes the new bounds atomically with show.
    asked.length = 0
    calls.length = 0
    await views.show('b', RESIZED)
    expect(asked).toEqual(['show b'])
    expect(calls[0]?.args).toEqual({ id: 'b', bounds: RESIZED })

    // Switching to an unopened tab hides the previous one first while the new one boots.
    views.leave('b')
    asked.length = 0
    await views.show('c', AT)
    expect(asked, 'nothing of it is there yet, so the other one goes first').toEqual(['hide', 'open c', 'hide'])
  })

  it('ignores degenerate collapsed bounds and never double-opens a booting tab', async () => {
    const { asked, views } = shell()
    views.heard({ type: 'state', id: 'a', loading: false })
    await views.show('a', AT)
    asked.length = 0
    // Transient 0x0 or tiny bounds during layout must never shrink a live chat webview to 1x1.
    await views.move('a', { x: 0, y: 0, width: 0, height: 0 })
    await views.move('a', AT)
    expect(asked).toEqual([])

    // Booting tab b once, then clicking b again while still waiting must not call open twice.
    await views.show('b', AT)
    asked.length = 0
    await views.show('b', AT)
    expect(asked).toEqual([])
    await views.hideAll()
    expect(asked).toEqual(['hide'])
  })

  it('supports back, forward, home navigation and live page titles', async () => {
    const { asked, views } = shell()
    views.heard({ type: 'title', id: 'a', title: '  My Thread  ' })
    expect(views.title('a')).toBe('My Thread')
    await Promise.all([views.back('a'), views.forward('a'), views.home('a')])
    expect(asked).toEqual(['go a', 'go a', 'go a'])
  })

  it('say when nothing comes, also after trying again and while another one is looked at', async () => {
    vi.useFakeTimers()
    const { asked, views } = shell()
    views.heard({ type: 'state', id: 'a', loading: false, failed: true })
    expect(views.arrival('a')).toBe('silent')
    void views.retry('a')
    expect(views.arrival('a')).toBe('waiting')
    await vi.advanceTimersByTimeAsync(21_000)
    expect([views.arrival('a'), asked]).toEqual(['silent', ['go a']])
    vi.useRealTimers()
    views.heard({ type: 'state', id: 'b', loading: true })
    views.heard({ type: 'state', id: 'b', loading: false, failed: true })
    expect(views.arrival('b'), 'it had shown something').toBe('here')
  })

  it('are still known after our own page was loaded again', async () => {
    let kept: string[] = []
    const memory = { read: () => kept, write: (ids: string[]) => void (kept = ids) }
    const first = createEmbedded(async () => undefined, () => true, memory)
    first.heard({ type: 'state', id: 'a', loading: true })
    await first.show('a', AT)
    const again = createEmbedded(async () => undefined, () => true, memory)
    expect(again.arrival('a')).toBe('here')
    await again.show('a', AT)
    await again.keepOnly(new Set())
    expect([again.arrival('a'), kept]).toEqual(['waiting', []])
  })

  it('go when the server has closed them, and are asked nothing any more', async () => {
    const { asked, views } = shell()
    await views.show('a', AT)
    await views.show('b', AT)
    asked.length = 0
    await views.keepOnly(new Set(['b']))
    await views.keepOnly(new Set(['b']))
    await views.move('a', RESIZED)
    expect(asked).toEqual(['close a'])
  })

  it('say why one did not open, and go on with the next', async () => {
    const { views } = shell({ web_view_open: new Error('代理断开了') })
    await expect(views.show('a', AT)).rejects.toThrow('代理断开了')
    await expect(views.hide('a')).resolves.toBeUndefined()
  })
})

it('validates and compares rectangles cleanly', () => {
  expect(isValidBounds(AT)).toBe(true)
  expect(isValidBounds({ x: 0, y: 0, width: 10, height: 10 })).toBe(false)
  expect(sameBounds(AT, { ...AT })).toBe(true)
  expect(sameBounds(AT, RESIZED)).toBe(false)
})

it('never covers a line of the page beside it', () => {
  const box = { left: 100.4, top: 50.6, right: 300.5, bottom: 200.2 }
  expect(rectangleOf({ getBoundingClientRect: () => box as DOMRect })).toEqual({ x: 101, y: 51, width: 199, height: 149 })
})

it('zooms round in a circle', () => {
  expect([nextZoom(100), nextZoom(110), nextZoom(125), nextZoom(90), nextZoom(73)]).toEqual([110, 125, 90, 100, 100])
})

it('gives the reason of the server and invents none', () => {
  expect(whyNot({ code: 'proxy_down', text: '代理「东京」连不上', params: { name: '东京' } })).toContain('东京')
  expect([whyNot(null), whyNot(undefined), whyNot('panic at views.rs'), whyNot(new Error('x'))]).toEqual(['', '', '', ''])
})
