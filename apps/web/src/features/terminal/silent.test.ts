import { Terminal } from '@xterm/xterm'
import { expect, it } from 'vitest'

import { answerNothing } from './silent'

/** Everything xterm.js would answer: position, state, kind, modes, size, settings, colours. */
const QUESTIONS = ['\x1b[6n', '\x1b[5n', '\x1b[?6n', '\x1b[c', '\x1b[0c', '\x1b[>c', '\x1b[=c', '\x1b[?2004$p', '\x1b[4$p', '\x1b[18t', '\x1bP$qm\x1b\\', '\x1b]10;?\x07', '\x1b]11;?\x1b\\', '\x1b]4;1;?\x07']

it('answers no question a program asks its terminal', async () => {
  const terminal = new Terminal({ allowProposedApi: true })
  const said: string[] = []
  terminal.onData((data) => said.push(data))
  answerNothing(terminal)
  await new Promise<void>((done) => terminal.write(QUESTIONS.join('') + 'after', done))
  expect(said).toEqual([])
  expect(terminal.buffer.active.getLine(0)?.translateToString(true)).toBe('after')
})
