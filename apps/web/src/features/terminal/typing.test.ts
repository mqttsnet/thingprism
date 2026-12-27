import { afterEach, describe, expect, it, vi } from 'vitest'

import { pendingQuestion } from '@/shared/ui/dialogs'
import { currentToast } from '@/shared/ui/toast'

import { linesIn, mayPaste } from './paste'
import { LONGEST, typingInto } from './typing'

const settle = () => new Promise((resolve) => setTimeout(resolve))

describe('typing', () => {
  it('sends one after the other, and together what came meanwhile', async () => {
    const arrived: object[] = []
    let free = () => {}
    const typing = typingInto((input) => (arrived.push(input), new Promise<void>((done) => (free = done))), vi.fn())
    typing.raw('l')
    typing.raw('s')
    typing.raw(' ')
    typing.text('一段')
    typing.raw('x')
    typing.key('enter')
    for (let i = 0; i < 5; i++) {
      await settle()
      free()
    }
    expect(arrived).toEqual([{ raw: 'l' }, { raw: 's ' }, { text: '一段' }, { raw: 'x' }, { key: 'enter' }])
  })

  it('drops what waits when something did not arrive, and goes on with what is typed later', async () => {
    const failed = vi.fn()
    const send = vi.fn().mockRejectedValueOnce(new Error('gone')).mockResolvedValue(undefined)
    const typing = typingInto(send, failed)
    typing.raw('rm ')
    typing.raw('-r x')
    await settle()
    expect(failed).toHaveBeenCalledOnce()
    typing.raw('ok')
    await settle()
    expect(send.mock.calls.map(([input]) => input)).toEqual([{ raw: 'rm ' }, { raw: 'ok' }])
  })

  it('divides what is longer than the server takes', async () => {
    const send = vi.fn().mockResolvedValue(undefined)
    typingInto(send, vi.fn()).raw('x'.repeat(LONGEST + 5))
    await settle()
    expect(send.mock.calls.map(([input]) => (input as { raw: string }).raw.length)).toEqual([LONGEST, 5])
  })
})

describe('pasting', () => {
  afterEach(() => pendingQuestion.value?.answer(null))

  it('counts lines, however they are divided', () => {
    expect(['one', 'one\n', 'a\r\nb', 'a\rb\rc\r'].map(linesIn)).toEqual([1, 1, 2, 3])
  })

  it('asks before several lines, or one that would be sent, and does not repeat the text', async () => {
    expect(await mayPaste('ls -l')).toBe(true)
    expect(pendingQuestion.value).toBeNull()
    for (const text of ['rm geheim\nrm other', 'rm geheim\n']) {
      const asked = mayPaste(text)
      expect(JSON.stringify(pendingQuestion.value?.question)).not.toContain('geheim')
      pendingQuestion.value?.answer(null)
      expect(await asked).toBe(false)
    }
    const asked = mayPaste('a\nb')
    pendingQuestion.value?.answer('yes')
    expect(await asked).toBe(true)
  })

  it('refuses what is too long, and says so', async () => {
    expect(await mayPaste('x'.repeat(LONGEST + 1))).toBe(false)
    expect(currentToast.value?.tone).toBe('error')
  })
})
