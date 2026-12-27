import { describe, expect, it } from 'vitest'

import { createEmbedded, nextZoom, rectangleOf, whyNot } from './embedded'

const AT = { x: 0, y: 0, width: 10, height: 10 }

function shell(answers: Record<string, unknown> = {}) {
  const asked: string[] = []
  const invoke = async (command: string, args?: Record<string, unknown>) => {
    asked.push([command.replace('web_view_', ''), args?.id].filter(Boolean).join(' '))
    const answer = answers[command]
    if (answer instanceof Error) throw answer
    // The first answers last: order must not depend on how long each takes.
    await new Promise((done) => setTimeout(done, command === 'web_view_open' ? 5 : 0))
    return answer
  }
  return { asked, views: createEmbedded(invoke, () => true) }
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
    await Promise.all([views.show('a', AT), views.hide('a'), views.show('b', AT), views.move('b', AT)])
    expect(asked).toEqual(['open a', 'show a', 'hide a', 'open b', 'show b', 'bounds b'])
  })

  it('go when the server has closed them, and are asked nothing any more', async () => {
    const { asked, views } = shell()
    await views.show('a', AT)
    await views.show('b', AT)
    asked.length = 0
    await views.keepOnly(new Set(['b']))
    await views.keepOnly(new Set(['b']))
    await views.move('a', AT)
    expect(asked).toEqual(['close a'])
  })

  it('say why one did not open, and go on with the next', async () => {
    const { views } = shell({ web_view_open: new Error('代理断开了') })
    await expect(views.show('a', AT)).rejects.toThrow('代理断开了')
    await expect(views.hide('a')).resolves.toBeUndefined()
  })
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
