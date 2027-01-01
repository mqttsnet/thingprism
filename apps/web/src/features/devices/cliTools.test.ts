import { describe, expect, it } from 'vitest'

import type { Account } from '@/features/accounts/api'
import type { Provider } from '@/features/accounts/vendors'

import { accountProtocols, compatibleAccounts, compatibleCliProviders, deviceSystem, endedSince, overtaken, splitCliTools, type DeviceTool, type ToolPackage } from './cliTools'

const makeProvider = (fields: Partial<Provider>): Provider =>
  ({
    id: 'tool-a',
    name: 'Tool A',
    vendor: 'Vendor',
    vendor_id: 'vendor',
    icon: 'key',
    kind: 'tool',
    use: 'work',
    personal_only: false,
    login_methods: ['browser'],
    open_modes: ['cli'],
    unproven: {},
    needs_base_url: false,
    supports: [],
    panels: [],
    options_schema: null,
    cli_install: {},
    cli_upgrade: {},
    homepage: '',
    cli_switch_protocols: [],
    cli_switch_needs_model: false,
    gateway_protocols: [],
    ...fields,
  }) as Provider

const makeAccount = (fields: Partial<Account>): Account =>
  ({
    id: 'acc-1',
    provider: 'relay',
    kind: 'api',
    name: 'Relay Main',
    status: 'ok',
    options: {},
    ...fields,
  }) as Account

describe('local CLI tool matching and partitioning', () => {
  it('normalises device OS strings to macos, windows or linux', () => {
    expect(deviceSystem('macOS 15.2')).toBe('macos')
    expect(deviceSystem('Darwin 24.0')).toBe('macos')
    expect(deviceSystem('Windows 11')).toBe('windows')
    expect(deviceSystem('Ubuntu 24.04 Linux')).toBe('linux')
  })

  it('matches API accounts and CLI targets by protocol without naming vendors', () => {
    const cliMessages = makeProvider({ id: 'cli-m', cli_switch_protocols: ['messages'] })
    const cliOpenAi = makeProvider({ id: 'cli-o', cli_switch_protocols: ['responses', 'chat'] })
    const relayAuto = makeProvider({ id: 'relay', kind: 'api', use: 'gateway', open_modes: [], gateway_protocols: ['chat', 'messages', 'responses'] })
    const directChat = makeProvider({ id: 'direct', kind: 'api', use: 'gateway', open_modes: [], gateway_protocols: ['chat'] })

    const autoAccount = makeAccount({ id: 'a1', provider: 'relay', options: { speaks: 'auto' } })
    const pinnedMessages = makeAccount({ id: 'a2', provider: 'relay', options: { speaks: 'messages' } })
    const chatOnly = makeAccount({ id: 'a3', provider: 'direct', options: {} })
    const paused = makeAccount({ id: 'a4', provider: 'relay', status: 'paused', options: { speaks: 'auto' } })

    expect(accountProtocols(autoAccount, relayAuto)).toEqual(['chat', 'messages', 'responses'])
    expect(accountProtocols(pinnedMessages, relayAuto)).toEqual(['messages'])
    expect(accountProtocols(makeAccount({ id: 'a5', provider: 'relay', options: { speaks: 'generate' } }), relayAuto)).toEqual(['generate'])
    expect(compatibleCliProviders(pinnedMessages, relayAuto, [cliMessages, cliOpenAi]).map((p) => p.id)).toEqual(['cli-m'])
    expect(compatibleCliProviders(autoAccount, relayAuto, [cliMessages, cliOpenAi]).map((p) => p.id)).toEqual(['cli-m', 'cli-o'])

    const map = new Map([
      ['relay', relayAuto],
      ['direct', directChat],
    ])
    expect(compatibleAccounts(cliMessages, [autoAccount, pinnedMessages, chatOnly, paused], map).map((a) => a.id)).toEqual(['a1', 'a2'])
    expect(compatibleAccounts(cliOpenAi, [autoAccount, pinnedMessages, chatOnly, paused], map).map((a) => a.id)).toEqual(['a1', 'a3'])
  })

  it('splits official CLIs into installed and available lists for the device OS', () => {
    const installedTool = makeProvider({
      id: 'cli-one',
      cli_upgrade: { macos: 'npm install -g one@latest' },
      cli_switch_protocols: ['messages'],
    })
    const missingTool = makeProvider({
      id: 'cli-two',
      cli_install: { macos: 'npm install -g two' },
      homepage: 'https://example.com/two',
    })
    const customTool = makeProvider({ id: 'custom:123' })

    const { installed, available } = splitCliTools(
      {
        os: 'macOS 15.1',
        tools: [
          {
            provider: 'cli-one',
            mode: 'cli',
            version: '2.1.0',
            newer_version: '2.2.0',
            installed_by: 'command',
            path: '/usr/local/bin/one',
            active_base_url: 'https://thingroute.com',
            active_model: 'claude-opus-4-6',
            active_small_model: 'small-1',
            active_managed: true,
            takes_service: true,
            active_config_path: '/Users/me/.claude/settings.json',
          },
        ],
      },
      [installedTool, missingTool, customTool],
    )
    expect(installed).toHaveLength(1)
    expect(installed[0]).toMatchObject({
      version: '2.1.0',
      path: '/usr/local/bin/one',
      newerVersion: '2.2.0',
      upgradable: true,
      canSwitch: true,
      activeBaseUrl: 'https://thingroute.com',
      activeModel: 'claude-opus-4-6',
      activeManaged: true,
    })
    expect(available).toHaveLength(1)
    expect(available[0]).toMatchObject({
      installCmd: 'npm install -g two',
      homepage: 'https://example.com/two',
    })
  })

  it('offers to upgrade only the copy that the fixed command upgrades', () => {
    const provider = makeProvider({ id: 'cli-one', cli_upgrade: { macos: 'npm install -g one@latest' } })
    const upgradable = (os: string, installed_by: DeviceTool['installed_by']) =>
      splitCliTools({ os, tools: [{ provider: 'cli-one', mode: 'cli', version: '2.1.0', installed_by, active_managed: false, takes_service: true }] }, [provider]).installed[0]?.upgradable
    expect(upgradable('macOS 15.1', 'command')).toBe(true)
    for (const other of ['other', 'app', null] as const) expect(upgradable('macOS 15.1', other)).toBe(false)
    expect(upgradable('Windows 11', 'command')).toBe(false)
  })

  it('says once how an installation ended', () => {
    const at = (provider: string, state: ToolPackage['state']): ToolPackage => ({ provider, state, action: 'install', output: '', started_at: '2026-12-31T00:00:00Z' })
    const before = [at('a', 'running'), at('b', 'running'), at('c', 'failed')]
    const now = [at('a', 'done'), at('b', 'running'), at('c', 'failed'), at('d', 'done')]
    expect(endedSince(before, now).map((p) => p.provider)).toEqual(['a'])
    expect(endedSince(now, now)).toEqual([])
  })

  it('forgets an upgrade that did not work once another version is there', () => {
    expect(overtaken({ version: '2.9.1' }, '2.9.1')).toBe(false)
    expect(overtaken({ version: '2.9.1' }, '2.10.0')).toBe(true)
    expect(overtaken({ version: null }, '2.10.0')).toBe(false)
    expect(overtaken({ version: '2.9.1' }, null)).toBe(false)
  })
})
