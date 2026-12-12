import { afterEach, describe, expect, it, vi } from 'vitest'

import { copyText } from './clipboard'

const original = Object.getOwnPropertyDescriptor(navigator, 'clipboard')

function setClipboard(value: unknown) {
  Object.defineProperty(navigator, 'clipboard', { value, configurable: true })
}

afterEach(() => {
  if (original) Object.defineProperty(navigator, 'clipboard', original)
  else Reflect.deleteProperty(navigator, 'clipboard')
  Reflect.deleteProperty(document, 'execCommand')
  document.body.innerHTML = ''
})

describe('copyText', () => {
  it('uses the Clipboard API where the page has it', async () => {
    const writeText = vi.fn().mockResolvedValue(undefined)
    setClipboard({ writeText })
    expect(await copyText('令牌')).toBe(true)
    expect(writeText).toHaveBeenCalledWith('令牌')
  })

  it('falls back to a selected text area on plain-HTTP addresses', async () => {
    setClipboard(undefined)
    let selected = ''
    const execCommand = vi.fn(() => {
      const area = document.activeElement as HTMLTextAreaElement
      selected = area.value.slice(area.selectionStart, area.selectionEnd)
      return true
    })
    Object.defineProperty(document, 'execCommand', { value: execCommand, configurable: true })
    const button = document.createElement('button')
    document.body.append(button)
    button.focus()

    expect(await copyText('http://192.168.1.5:8736/invite/abc')).toBe(true)
    expect(execCommand).toHaveBeenCalledWith('copy')
    expect(selected).toBe('http://192.168.1.5:8736/invite/abc')
    expect(document.querySelector('textarea')).toBeNull()
    expect(document.activeElement).toBe(button)
  })

  it('falls back when the Clipboard API refuses, and reports failure when both do', async () => {
    setClipboard({ writeText: vi.fn().mockRejectedValue(new DOMException('denied', 'NotAllowedError')) })
    Object.defineProperty(document, 'execCommand', { value: () => false, configurable: true })
    expect(await copyText('x')).toBe(false)
  })
})
