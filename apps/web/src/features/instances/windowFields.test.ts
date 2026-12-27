import { describe, expect, it } from 'vitest'

import type { Provider } from '@/features/accounts/vendors'

import type { Instance } from './api'
import { createBody, fieldsFor, nameFrom, openModes, problemOf, updateBody } from './windowFields'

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
})
