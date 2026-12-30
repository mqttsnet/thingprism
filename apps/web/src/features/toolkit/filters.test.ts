import { describe, expect, it } from 'vitest'

import type { ToolkitItem } from './api'
import { matchesToolkitFilter, needsToolkitAttention, NO_TOOLKIT_FILTER, toolkitSummary } from './filters'

function makeItem(overrides: Partial<ToolkitItem> = {}): ToolkitItem {
  return {
    id: '1',
    kind: 'skill',
    name: 'code-review',
    description: 'Reviews pull requests',
    source: { code: 'own', text: '自己添加' },
    managed_by: null,
    version: '1.0.0',
    update_to: null,
    enabled_for: ['codex'],
    fixed_for: [],
    status: 'ok',
    status_reason: null,
    differs_in: null,
    tools: [],
    tokens: null,
    scripts: 0,
    public: false,
    builtin: false,
    signed_in: false,
    on_device: true,
    ...overrides,
  }
}

describe('toolkit filters', () => {
  const active = makeItem({ id: 'a', name: 'git-helper', description: 'Automate rebase', enabled_for: ['codex', 'claude'] })
  const disabled = makeItem({ id: 'b', name: 'playwright-mcp', kind: 'mcp', enabled_for: [], tools: [{ name: 'browser_click', description: '', enabled: true }] })
  const broken = makeItem({ id: 'c', name: 'github-mcp', kind: 'mcp', status: 'needs_login', enabled_for: ['claude'] })
  const outdated = makeItem({ id: 'd', name: 'docs-skill', update_to: '2.0.0', enabled_for: ['codex'] })

  it('summarizes total, enabled, disabled and attention items', () => {
    expect(toolkitSummary([active, disabled, broken, outdated])).toEqual({
      total: 4,
      enabled: 3,
      disabled: 1,
      attention: 2,
    })
    expect(needsToolkitAttention(active)).toBe(false)
    expect(needsToolkitAttention(broken)).toBe(true)
    expect(needsToolkitAttention(outdated)).toBe(true)
  })

  it('filters by status, tool and search keywords including MCP tool names', () => {
    expect(matchesToolkitFilter(active, { ...NO_TOOLKIT_FILTER, status: 'enabled' })).toBe(true)
    expect(matchesToolkitFilter(disabled, { ...NO_TOOLKIT_FILTER, status: 'disabled' })).toBe(true)
    expect(matchesToolkitFilter(outdated, { ...NO_TOOLKIT_FILTER, status: 'attention' })).toBe(true)
    expect(matchesToolkitFilter(active, { ...NO_TOOLKIT_FILTER, tool: 'claude' })).toBe(true)
    expect(matchesToolkitFilter(outdated, { ...NO_TOOLKIT_FILTER, tool: 'claude' })).toBe(false)
    expect(matchesToolkitFilter(disabled, { ...NO_TOOLKIT_FILTER, query: 'browser_click' })).toBe(true)
    expect(matchesToolkitFilter(active, { ...NO_TOOLKIT_FILTER, query: 'git rebase' })).toBe(true)
    expect(matchesToolkitFilter(active, { ...NO_TOOLKIT_FILTER, query: 'nonexistent' })).toBe(false)
  })
})
