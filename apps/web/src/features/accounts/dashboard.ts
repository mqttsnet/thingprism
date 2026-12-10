import { IconUserCircle } from '@tabler/icons-vue'

import type { AttentionItem, AttentionSource, DashboardStat, SetupStep } from '@/app/dashboard'
import { api, unwrap } from '@/shared/api/client'

import type { Account } from './api'
import { STATES } from './accountFilters'

function fetchAccounts(workspaceId: string) {
  return unwrap(api.GET('/api/workspaces/{workspace_id}/accounts', { params: { path: { workspace_id: workspaceId } } }))
}

const state = (value: string) => STATES.find((s) => s.value === value)!

/** Lines of 需要处理 for the accounts a member can use: each links to the list filtered to them. */
export function accountAttention(accounts: Account[], workspaceId: string): AttentionItem[] {
  const usable = accounts.filter((a) => a.can_use)
  const count = (value: string) => usable.filter(state(value).test).length
  const to = (value: string) => ({ name: 'accounts', params: { workspaceId }, query: { state: value } })
  const lines: (Omit<AttentionItem, 'count' | 'to' | 'label'> & { state: string; label: (n: number) => string })[] = [
    {
      id: 'accounts-offline',
      state: 'offline',
      tone: 'error',
      label: (n) => `${n} 个账号的执行节点离线`,
      hint: '节点上线前，这些账号不能登录和发布',
      action: '查看',
    },
    {
      id: 'accounts-verification',
      state: 'needs_verification',
      tone: 'warning',
      label: (n) => `${n} 个账号需要处理平台验证`,
      hint: '接管浏览器，按平台提示完成验证',
      action: '去处理',
    },
    {
      id: 'accounts-login',
      state: 'logged_out',
      tone: 'warning',
      label: (n) => `${n} 个账号需要登录`,
      hint: '登录失效或还没有登录过，排期发布会失败',
      action: '去登录',
    },
    {
      id: 'accounts-paused',
      state: 'paused',
      tone: 'info',
      label: (n) => `${n} 个账号暂停了发布`,
      hint: '恢复前不会发布排期的内容',
      action: '查看',
    },
    {
      id: 'accounts-exit',
      state: 'exit_changed',
      tone: 'info',
      label: (n) => `${n} 个账号的代理出口有变化`,
      hint: '出口 IP 或位置和上次不同',
      action: '查看',
    },
  ]
  return lines.flatMap(({ state: value, label, ...line }) => {
    const n = count(value)
    return n ? [{ ...line, label: label(n), count: n, to: to(value) }] : []
  })
}

export const attention: AttentionSource[] = [
  { id: 'accounts', order: 20, fetch: async (workspaceId) => accountAttention(await fetchAccounts(workspaceId), workspaceId) },
]

export const stats: DashboardStat[] = [
  {
    id: 'accounts',
    label: '平台账号',
    icon: IconUserCircle,
    tone: 'info',
    order: 25,
    async fetch(workspaceId) {
      const accounts = await fetchAccounts(workspaceId)
      const ready = accounts.filter(state('ready').test).length
      return { value: accounts.length, hint: accounts.length ? `${ready} 个可以发布` : undefined }
    },
    to: (workspaceId) => ({ name: 'accounts', params: { workspaceId } }),
  },
]

export const steps: SetupStep[] = [
  {
    id: 'first-account',
    label: '添加平台账号',
    hint: '登录一次，之后发布由执行节点自动完成',
    order: 60,
    doneBy: 'admin',
    waitingHint: '管理员添加平台账号后就可以发布',
    check: async (workspaceId) => (await fetchAccounts(workspaceId)).length > 0,
    action: { label: '添加账号', to: (workspaceId) => ({ name: 'accounts', params: { workspaceId }, query: { add: '1' } }) },
  },
]
