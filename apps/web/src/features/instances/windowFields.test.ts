import { describe, expect, it } from 'vitest'

import type { Provider } from '@/features/accounts/vendors'

import type { Instance } from './api'
import { createBody, fieldsFor, nameFrom, openModes, problemOf, updateBody, usualTerminal } from './windowFields'

const window = {
  id: 'w1',
  name: '商城后端',
  provider: 'codex',
  account_id: null,
  pool_id: 'p1',
  working_dir: '~/code/shop-api',
  open_mode: 'cli',
  space: 'new',
  copy_from: null,
  device_id: 'd1',
  proxy_id: null,
  terminal: 'iterm',
  args: '',
  share: true,
} as unknown as Instance

describe('the settings of a window', () => {
  it('start from what is known', () => {
    const created = fieldsFor({ kind: 'new', provider: 'codex', binding: { kind: 'account', id: 'a1' } })
    expect(created).toMatchObject({ provider: 'codex', binding: 'account:a1' })
    expect(fieldsFor({ kind: 'edit', instance: window })).toMatchObject({ name: '商城后端', binding: 'pool:p1', terminal: 'iterm' })
  })

  it('need a folder and an account', () => {
    const fields = { ...fieldsFor({ kind: 'new', provider: 'codex' }), workingDir: '  ' }
    expect(problemOf(fields)).toBe('folder')
    expect(problemOf({ ...fields, workingDir: '~/x' })).toBe('binding')
    expect(problemOf({ ...fields, workingDir: '~/x', binding: 'pool:p1' })).toBeNull()
  })

  it('can do without a folder, which is then not remembered', () => {
    const fields = { ...fieldsFor({ kind: 'new', provider: 'codex' }), binding: 'pool:p1', temporary: true, workingDir: '~/left-over' }
    expect(problemOf(fields)).toBeNull()
    expect(createBody(fields, '临时窗口')).toMatchObject({ temporary: true, remember: false, working_dir: '', name: '临时窗口' })
    expect(createBody({ ...fields, temporary: false }, '')).toMatchObject({ temporary: false, remember: true, working_dir: '~/left-over' })
    expect(updateBody(fields, window)).not.toHaveProperty('working_dir')
  })

  it('take the name of the folder when nobody gave one', () => {
    expect(nameFrom('~/code/shop-api/')).toBe('shop-api')
    expect(nameFrom('D:\\work\\brand-site')).toBe('brand-site')
    const fields = { ...fieldsFor({ kind: 'new', provider: 'codex' }), binding: 'pool:p1', workingDir: '~' }
    expect(createBody(fields, '新窗口').name).toBe('新窗口')
  })

  it('send a terminal only for the command line, and a copy only when one is made', () => {
    const fields = { ...fieldsFor({ kind: 'edit', instance: window }), copyFrom: 'w9' }
    expect(createBody(fields, '').terminal).toBe('iterm')
    expect(createBody({ ...fields, openMode: 'desktop' }, '').terminal).toBeNull()
    expect(createBody(fields, '').copy_from).toBeNull()
    expect(createBody({ ...fields, space: 'copy' }, '').copy_from).toBe('w9')
  })

  it('need a model with an API key, where the tool has to be told one', () => {
    const fields = { ...fieldsFor({ kind: 'new', provider: 'opencode' }), binding: 'account:k1', workingDir: '~/x' }
    expect(problemOf(fields, { service: true, needsModel: true })).toBe('model')
    expect(problemOf(fields, { service: true })).toBeNull()
    expect(problemOf({ ...fields, model: 'deepseek-chat' }, { service: true, needsModel: true })).toBeNull()
    expect(createBody({ ...fields, model: ' deepseek-chat ' }, '')).toMatchObject({ account_id: 'k1', model: 'deepseek-chat', small_model: null })
    const kept = { ...window, model: 'auto', small_model: 'lite' } as Instance
    expect(updateBody(fieldsFor({ kind: 'edit', instance: kept }), kept)).toMatchObject({ model: 'auto', small_model: 'lite' })
  })

  it('leave the account alone unless it was changed', () => {
    const fields = fieldsFor({ kind: 'edit', instance: window })
    expect(updateBody({ ...fields, name: '新名字' }, window)).not.toHaveProperty('pool_id')
    expect(updateBody({ ...fields, binding: 'account:a2' }, window)).toMatchObject({ account_id: 'a2', pool_id: null })
  })
})

describe('ways to open a tool', () => {
  it('put those not known to work last', () => {
    const provider = { open_modes: ['desktop', 'cli'], unproven: { desktop: { code: 'x', text: 'x' } } } as unknown as Provider
    expect(openModes(provider)).toEqual([
      { mode: 'cli', usable: true },
      { mode: 'desktop', usable: false },
    ])
    expect(openModes(undefined)).toEqual([])
  })

  it('offers one on the systems where it was tried', () => {
    const provider = { id: 'claude', open_modes: ['desktop', 'cli'], unproven: { desktop: { code: 'x', text: 'x' } }, proven_on: { desktop: ['macos'] } } as unknown as Provider
    const usable = (os: string) => openModes(provider, { tools: [], os }).find((m) => m.mode === 'desktop')?.usable
    expect([usable('macOS 27.3'), usable('Windows 11'), openModes(provider)[0]?.mode]).toEqual([true, false, 'cli'])
  })

  it('begins with the one the computer has', () => {
    const provider = { id: 'codex', open_modes: ['desktop', 'cli'], unproven: {} } as unknown as Provider
    const tool = (mode: string) => ({ provider: 'codex', mode, path: '/x', version: null, active_managed: false, takes_service: true })
    expect(openModes(provider, { tools: [tool('cli')] })[0]?.mode).toBe('cli')
    expect(openModes(provider, { tools: [tool('cli'), tool('desktop')] })[0]?.mode).toBe('desktop')
    expect(openModes(provider, { tools: [] })[0]?.mode).toBe('desktop')
  })
})

describe('the usual terminal', () => {
  it('is taken only where the computer has it', () => {
    const mac = { terminals: [{ id: 'iterm', name: 'iTerm' }] }
    expect([usualTerminal(mac, 'iterm'), usualTerminal(mac, 'wezterm'), usualTerminal(undefined, 'iterm')]).toEqual(['iterm', '', ''])
  })
})
