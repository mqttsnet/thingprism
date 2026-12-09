import type { LocationQuery } from 'vue-router'

import type { Account } from './api'

/** The filters above the accounts, kept in the URL so a filtered list can be shared or reopened. */
export interface AccountFilter {
  q: string
  platform: string
  state: string
  tag: string
  /** A member's user ID, `none` for accounts without an owner, or empty for all. */
  owner: string
  runner: string
}

export const NO_FILTER: AccountFilter = { q: '', platform: '', state: '', tag: '', owner: '', runner: '' }

/** States a member looks for, from "can publish" to what needs a hand. One account can be in several. */
export const STATES: { value: string; label: string; test: (a: Account) => boolean }[] = [
  { value: 'ready', label: '可以发布', test: (a) => a.status === 'active' && !a.paused && a.environment.runner_online },
  { value: 'logged_out', label: '需要登录', test: (a) => a.status === 'logged_out' },
  { value: 'needs_verification', label: '需要验证', test: (a) => a.status === 'needs_verification' },
  { value: 'paused', label: '已暂停', test: (a) => a.paused },
  { value: 'busy', label: '正在使用', test: (a) => !!a.lease },
  { value: 'exit_changed', label: '代理出口有变化', test: (a) => a.environment.exit_changed },
  { value: 'offline', label: '执行节点离线', test: (a) => a.status !== 'disabled' && !a.environment.runner_online },
  { value: 'disabled', label: '已停用', test: (a) => a.status === 'disabled' },
]

export function matches(a: Account, f: AccountFilter): boolean {
  if (f.platform && a.platform !== f.platform) return false
  if (f.state && !STATES.find((s) => s.value === f.state)?.test(a)) return false
  if (f.tag && !a.tags.includes(f.tag)) return false
  if (f.owner && (f.owner === 'none' ? a.owner_id !== null : a.owner_id !== f.owner)) return false
  if (f.runner && a.environment.runner_id !== f.runner) return false
  const q = f.q.trim().toLowerCase()
  if (!q) return true
  return [a.name, a.platform_uid ?? '', a.notes, ...a.tags].some((text) => text.toLowerCase().includes(q))
}

export function isFiltered(f: AccountFilter): boolean {
  return Object.values(f).some((value) => value.trim() !== '')
}

export function filterFromQuery(query: LocationQuery): AccountFilter {
  const read = (key: keyof AccountFilter) => (typeof query[key] === 'string' ? query[key] : '')
  return { q: read('q'), platform: read('platform'), state: read('state'), tag: read('tag'), owner: read('owner'), runner: read('runner') }
}

/** The query for `f`, leaving other query keys alone and dropping empty filters. */
export function filterToQuery(f: AccountFilter, query: LocationQuery): LocationQuery {
  const next: LocationQuery = { ...query }
  for (const key of Object.keys(NO_FILTER) as (keyof AccountFilter)[]) {
    if (f[key].trim()) next[key] = f[key]
    else delete next[key]
  }
  return next
}
