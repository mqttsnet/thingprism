import type { SelectGroupOption, SelectOption } from 'naive-ui'

import type { ModelChoice } from './api'

/** One model of one service, as a select value. */
export const choiceKey = (c: { provider_id: string; model: string }) => `${c.provider_id}|${c.model}`

export interface ModelOption extends SelectOption {
  label: string
  value: string
  /** The service's name, so typing it finds its models too. */
  provider: string
}

/**
 * Options for picking a model: grouped by service when there are several services, the workspace
 * default marked. `workspaceDefault` adds a first option (value `''`) meaning "whatever the default is".
 */
export function modelOptions(choices: ModelChoice[], workspaceDefault?: string): (ModelOption | SelectGroupOption)[] {
  const groups = new Map<string, ModelOption[]>()
  for (const c of choices) {
    const option = { label: `${c.model}${c.is_default ? '（默认）' : ''}`, value: choiceKey(c), provider: c.provider_name }
    groups.set(c.provider_name, [...(groups.get(c.provider_name) ?? []), option])
  }
  const head: ModelOption[] = workspaceDefault ? [{ label: workspaceDefault, value: '', provider: '' }] : []
  if (groups.size <= 1) return [...head, ...[...groups.values()].flat()]
  return [...head, ...[...groups].map(([label, children]) => ({ type: 'group' as const, label, key: label, children }))]
}

/** Match the typed text against the model name or its service's name, ignoring case. */
export function matchModel(pattern: string, option: { label?: unknown; provider?: unknown }): boolean {
  const text = pattern.trim().toLowerCase()
  if (!text) return true
  return `${option.label ?? ''} ${option.provider ?? ''}`.toLowerCase().includes(text)
}
