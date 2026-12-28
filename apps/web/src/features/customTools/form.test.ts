import { describe, expect, it } from 'vitest'

import { fieldsOf, formFor, programOf, wrongIn } from './form'

describe('a tool of one’s own', () => {
  const form = { name: '内部助手', command: 'my-agent --safe', variable: '' }

  it('needs a name and a command', () => {
    expect(wrongIn(formFor())).toBe('name')
    expect(wrongIn({ ...form, command: ' ' })).toBe('command')
    expect(wrongIn(form)).toBeNull()
  })

  it('takes a variable only as programs know them', () => {
    expect(wrongIn({ ...form, variable: 'MY_AGENT_HOME' })).toBeNull()
    for (const variable of ['MY AGENT', '1HOME', '$HOME', 'A=B']) expect(wrongIn({ ...form, variable })).toBe('variable')
  })

  it('names the program that was looked for', () => {
    expect(['my-agent --safe', '"/opt/my agent/run" -x', ''].map(programOf)).toEqual(['my-agent', '/opt/my agent/run', ''])
  })

  it('sends no variable when there is none', () => {
    expect(fieldsOf({ name: ' x ', command: ' y ', variable: ' ' })).toEqual({ name: 'x', command: 'y', home_variable: null })
  })
})
