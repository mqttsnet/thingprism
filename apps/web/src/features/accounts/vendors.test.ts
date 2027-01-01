import { describe, expect, it } from 'vitest'

import { calledSo, groupVendors, ignoresProxy, isAdded, modeText, openedText, ownVendor, toolIcon, type Provider } from './vendors'

const vendors = new Map([
  ['openai', { icon: 'openai' }],
  ['google', { icon: 'gemini' }],
])

describe('the logo of a tool', () => {
  it('is its own where there is one, else its vendor\'s', () => {
    expect(toolIcon({ icon: 'antigravity', vendor_id: 'google' }, vendors)).toBe('antigravity')
    expect(toolIcon({ icon: 'codex', vendor_id: 'openai' }, vendors)).toBe('openai')
    expect(toolIcon({ icon: 'nobody', vendor_id: 'nobody' }, vendors)).toBeUndefined()
  })
})

describe('tools people added themselves', () => {
  const provider = (fields: Partial<Provider>) => ({ use: 'work', vendor_id: 'openai', ...fields }) as Provider
  const servers = [{ id: 'openai', name: 'OpenAI', icon: 'openai', order: 1, region: 'intl' as const }, { id: 'custom', name: '自定义', icon: 'custom', order: 2, region: 'intl' as const }]
  const mine = [provider({ id: 'custom:1', name: '助手', vendor_id: 'custom' }), provider({ id: 'custom:2', name: '脚本', vendor_id: 'custom' })]

  it('are each a vendor of their own, after the built-in ones', () => {
    const vendors = groupVendors(servers, [provider({ id: 'codex' }), provider({ id: 'custom', use: 'gateway', vendor_id: 'custom' }), ...mine])
    expect(vendors.map((v) => [v.id, v.name, v.work?.id, v.gateway?.id])).toEqual([
      ['openai', 'OpenAI', 'codex', undefined],
      ['custom', '自定义', undefined, 'custom'],
      ['custom:1', '助手', 'custom:1', undefined],
      ['custom:2', '脚本', 'custom:2', undefined],
    ])
  })

  it('lend their name to their accounts', () => {
    expect(ownVendor({ vendor_id: 'custom' }, 'custom:1').vendor_id).toBe('custom:1')
    expect(ownVendor({ vendor_id: 'openai' }, 'codex').vendor_id).toBe('openai')
    expect([isAdded('custom'), isAdded('custom:1'), isAdded(null)]).toEqual([false, true, false])
  })
})

describe('looking for an AI', () => {
  const provider = (fields: Partial<Provider>) => ({ kind: 'tool', use: 'work', supports: ['proxy'], ...fields }) as Provider
  const openai = { id: 'openai', name: 'OpenAI', icon: 'openai', region: 'intl' as const, work: provider({ id: 'codex', name: 'Codex' }), chat: provider({ id: 'chatgpt', name: 'ChatGPT' }) }

  it('finds it by the name of what people use, not only by that of its maker', () => {
    for (const words of ['open', 'chatgpt', ' Codex ', '']) expect(calledSo(openai, words)).toBe(true)
    expect(calledSo(openai, 'claude')).toBe(false)
  })

  it('finds it by a name it had before', () => {
    const xai = { ...openai, id: 'xai', name: 'xAI', chat: undefined, work: provider({ id: 'grok', name: 'Grok Build' }) }
    expect(calledSo(xai, 'cursor')).toBe(true)
  })

  it('says of a tool whether it keeps to a proxy, and nothing of a website', () => {
    expect([ignoresProxy(provider({ supports: [] })), ignoresProxy(provider({})), ignoresProxy(provider({ kind: 'web', supports: [] })), ignoresProxy(undefined)]).toEqual([true, false, false, false])
  })
})

describe('what a tool is called when it opens as an app', () => {
  const tool = { name: 'Tool', desktop_name: '' }
  const renamed = { name: 'Tool', desktop_name: 'Other App' }

  it('goes by the name of the app where that is another one', () => {
    expect([openedText(tool, 'cli'), openedText(tool, 'desktop')]).toEqual(['Tool · 命令行', 'Tool · 桌面版'])
    expect([openedText(renamed, 'cli'), openedText(renamed, 'desktop')]).toEqual(['Tool · 命令行', 'Other App 桌面版（Tool）'])
    expect([modeText(renamed, 'desktop'), modeText(renamed, 'cli'), modeText(undefined, 'desktop')]).toEqual(['Other App 桌面版', '命令行', '桌面版'])
  })
})
