import { WebLinksAddon } from '@xterm/addon-web-links'
import { Terminal } from '@xterm/xterm'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'

import { openExternal } from '@/shared/lib/openExternal'
import { pendingQuestion } from '@/shared/ui/dialogs'

import { hiddenLinks } from './links'

const opened = vi.fn()
beforeEach(() => void vi.stubGlobal('open', opened))
afterEach(() => {
  pendingQuestion.value?.answer(null)
  opened.mockReset()
  vi.unstubAllGlobals()
})

const click = new MouseEvent('click')
const settle = () => new Promise((resolve) => setTimeout(resolve))

/** A link that says `text` and leads to `target`, and a click on it. */
async function clicked(text: string, target: string) {
  const terminal = new Terminal({ cols: 80 })
  await new Promise<void>((done) => terminal.write(`见 \x1b]8;;${target}\x1b\\${text}\x1b]8;;\x1b\\ 。`, done))
  const hovered = vi.fn()
  const links = hiddenLinks(() => terminal, hovered)
  const range = { start: { x: 4, y: 1 }, end: { x: 3 + text.length, y: 1 } }
  links.hover?.(click, target, range)
  links.activate(click, target, range)
  await settle()
  return { address: hovered.mock.calls[0]?.[0] as string | null }
}

it('shows where a link really leads, and asks when its text says something else', async () => {
  for (const text of ['click here', 'https://bank.example/login', 'evil.example/x']) {
    const { address } = await clicked(text, 'https://bank.example@evil.example/x')
    expect(address).toBe('https://bank.example@evil.example/x')
    expect(opened).not.toHaveBeenCalled()
    expect(pendingQuestion.value?.question).toMatchObject({ title: expect.stringContaining('evil.example') as string, description: address })
    pendingQuestion.value?.answer(null)
    await settle()
    expect(opened).not.toHaveBeenCalled()
  }
  await clicked('click here', 'https://evil.example/x')
  pendingQuestion.value?.answer('yes')
  await settle()
  expect(opened).toHaveBeenCalledWith('https://evil.example/x', '_blank', 'noopener,noreferrer')
})

it('opens a link that says its address, and nothing that is no web address', async () => {
  await clicked('https://docs.example', 'https://docs.example/')
  expect(pendingQuestion.value).toBeNull()
  expect(opened).toHaveBeenCalledExactlyOnceWith('https://docs.example/', '_blank', 'noopener,noreferrer')
  for (const target of ['file:///etc/passwd', 'javascript:alert(1)', 'vscode://x']) {
    expect((await clicked('click here', target)).address).toBeNull()
    expect(pendingQuestion.value).toBeNull()
  }
  expect(opened).toHaveBeenCalledOnce()
})

it('opens an address that stands on the screen without asking', async () => {
  const terminal = new Terminal({ cols: 80 })
  const provided = vi.spyOn(terminal, 'registerLinkProvider')
  terminal.loadAddon(new WebLinksAddon((_event, address) => openExternal(address)))
  await new Promise<void>((done) => terminal.write('see https://docs.example/a now', done))
  provided.mock.calls[0]![0].provideLinks(1, (links) => links?.[0]?.activate(click, links[0].text))
  expect(pendingQuestion.value).toBeNull()
  expect(opened).toHaveBeenCalledExactlyOnceWith('https://docs.example/a', '_blank', 'noopener,noreferrer')
})
