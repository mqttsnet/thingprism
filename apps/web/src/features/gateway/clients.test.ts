import { describe, expect, it } from 'vitest'

import { baseAddress, CLIENTS, curlSnippet, freeName, lacksAlias, limitFromText, limitToText, mcpAddress, modelAddress, poolFor } from './clients'

const addresses = { local: 'http://127.0.0.1:8736', lan: 'http://192.0.2.20:8736', server: null }

describe('gateway addresses', () => {
  it('are those of whoever may connect', () => {
    expect(modelAddress({ scope: 'local', addresses })).toBe('http://127.0.0.1:8736/v1')
    expect(mcpAddress({ scope: 'lan', addresses })).toBe('http://192.0.2.20:8736/mcp')
    expect(baseAddress({ scope: 'server', addresses })).toBe(addresses.local)
    const container = { ...addresses, lan: null }
    expect(baseAddress({ scope: 'lan', addresses: container }, 'http://192.0.2.7:8736')).toBe('http://192.0.2.7:8736')
    expect(baseAddress({ scope: 'lan', addresses: container }, 'http://127.0.0.1:8736')).toBe(addresses.local)
    expect(baseAddress({ scope: 'server', addresses: { ...addresses, server: 'https://ai.example.com' } })).toBe('https://ai.example.com')
  })
})

describe('applications', () => {
  it('have an id each, and a text only where an address and a key are not enough', () => {
    expect(new Set(CLIENTS.map((c) => c.id)).size).toBe(CLIENTS.length)
    for (const client of CLIENTS.filter((c) => c.config)) {
      const text = client.config!('http://127.0.0.1:8736', 'tpg_test')
      expect(text, client.id).toContain('http://127.0.0.1:8736')
      expect(text, 'nothing else has to be set').toContain('tpg_test')
    }
  })

  it('ask for an alias only while nothing here has a name they know', () => {
    const picky = { alias: 'claude-*' }
    expect(lacksAlias(picky, [{ name: 'gpt-5' }])).toBe(true)
    expect(lacksAlias(picky, [{ name: 'claude-*' }])).toBe(false)
    expect(lacksAlias(picky, [{ name: 'claude-opus-5-6' }])).toBe(false)
    expect(lacksAlias({}, [])).toBe(false)
  })

  it('get a name that is free', () => {
    expect(freeName('Dify', [])).toBe('Dify')
    expect(freeName('Dify', [{ name: 'Dify' }, { name: 'Dify 2' }])).toBe('Dify 3')
  })

  it('are connected to a pool that somebody is in', () => {
    const [work, empty, full] = [{ use: 'launch', members: [{}] }, { use: 'gateway', members: [] }, { use: 'gateway', members: [{}] }] as unknown as Parameters<typeof poolFor>[0]
    expect(poolFor([work!, empty!, full!], true)).toBe(full)
    expect(poolFor([work!, empty!], true), 'then every key of the workspace').toBeUndefined()
    expect(poolFor([work!, empty!], false), 'there is nothing else they may give').toBe(empty)
    expect(poolFor([work!], false)).toBeUndefined()
  })

  it('take a monthly limit in millions of tokens', () => {
    expect(limitFromText('20')).toBe(20_000_000)
    expect(limitFromText('0.5')).toBe(500_000)
    expect(limitFromText(' ')).toBeNull()
    expect(limitFromText('many')).toBeUndefined()
    expect(limitFromText('-3')).toBeUndefined()
    expect(limitToText(20_000_000)).toBe('20')
    expect(limitToText(null)).toBe('')
  })

  it('builds a ready-to-run curl snippet for models or chat completions', () => {
    const modelsCmd = curlSnippet('http://127.0.0.1:8736/v1', 'tpg_123')
    expect(modelsCmd).toContain('http://127.0.0.1:8736/v1/models')
    expect(modelsCmd).toContain('Authorization: Bearer tpg_123')

    const chatCmd = curlSnippet('http://127.0.0.1:8736/v1', 'tpg_123', 'my-model')
    expect(chatCmd).toContain('http://127.0.0.1:8736/v1/chat/completions')
    expect(chatCmd).toContain('"model":"my-model"')
  })
})
