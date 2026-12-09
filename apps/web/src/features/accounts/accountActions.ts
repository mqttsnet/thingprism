import type { ChannelInfo } from '@/features/channels/api'

import type { Account } from './api'

/** What a member can do to one account, shared by the cards and the list on 平台账号. */
export type AccountEvent =
  | 'details'
  | 'check'
  | 'login'
  | 'takeover'
  | 'pause'
  | 'resume'
  | 'confirmExit'
  | 'edit'
  | 'environment'
  | 'grants'
  | 'toggleDisabled'
  | 'remove'
  | 'connect'
  | 'target'
  | 'disconnect'

export interface Viewer {
  isAdmin: boolean
  canOperate: boolean
}

export interface NextStep {
  label: string
  event: 'login' | 'takeover' | 'resume' | 'connect' | 'target'
  /** Why it cannot be done right now, if it cannot. */
  blocked: string | null
}

const usable = (a: Account, who: Viewer) => who.canOperate && a.can_use

/** Why the account's login cannot be checked now, or null when it can. */
export function checkBlocked(a: Account): string | null {
  if (a.official) return '通过官方接口发布，没有浏览器可检查'
  if (a.checking) return '正在检查'
  if (a.status === 'disabled') return '账号已停用'
  return browserBlocked(a)
}

/** Why the account's browser cannot open now, or null when it can. */
export function browserBlocked(a: Account): string | null {
  if (a.lease) return '账号正在使用中，稍后再试'
  if (!a.environment.runner_id) return '还没有分配执行节点：在「浏览器环境」里选一个'
  if (!a.environment.runner_online) return '执行节点离线：启动它后再试'
  return null
}

/** The one thing to do first, if anything. */
export function nextStep(a: Account, who: Viewer, channel?: ChannelInfo | null): NextStep | null {
  if (!usable(a, who) || a.status === 'disabled') return null
  if (a.official) {
    if (a.status !== 'active') return { label: '授权', event: 'connect', blocked: null }
    if (channel?.gap) return { label: `选择${channel.targets}`, event: 'target', blocked: null }
    if (a.paused) return { label: '恢复发布', event: 'resume', blocked: null }
    return null
  }
  if (a.status === 'logged_out') return { label: '登录', event: 'login', blocked: browserBlocked(a) }
  if (a.status === 'needs_verification') return { label: '接管处理验证', event: 'takeover', blocked: browserBlocked(a) }
  if (a.paused) return { label: '恢复发布', event: 'resume', blocked: null }
  return null
}

export type MenuItem = {
  label: string
  key: AccountEvent
  disabled?: boolean
}

export function actionMenu(a: Account, who: Viewer, channel?: ChannelInfo | null): MenuItem[] {
  if (a.official) return officialMenu(a, who, channel ?? null)
  const items: MenuItem[] = []
  const blocked = browserBlocked(a) !== null
  items.push({ label: '详情和动态', key: 'details' })
  if (usable(a, who)) {
    items.push({ label: a.checking ? '正在检查登录…' : '检查登录状态', key: 'check', disabled: checkBlocked(a) !== null })
    items.push({ label: '打开浏览器（接管）', key: 'takeover', disabled: blocked })
    if (a.status !== 'logged_out') items.push({ label: '重新登录', key: 'login', disabled: blocked })
    items.push(a.paused ? { label: '恢复发布', key: 'resume' } : { label: '暂停发布', key: 'pause' })
  }
  if (who.isAdmin) {
    items.push(
      { label: '编辑名称和备注', key: 'edit' },
      { label: '浏览器环境', key: 'environment', disabled: !!a.lease },
      { label: '授权成员', key: 'grants' },
      { label: a.status === 'disabled' ? '启用账号' : '停用账号', key: 'toggleDisabled' },
      { label: '删除账号', key: 'remove', disabled: !!a.lease },
    )
  }
  return items
}

/** An account published through its platform's official API: authorized, not logged in, no browser. */
function officialMenu(a: Account, who: Viewer, channel: ChannelInfo | null): MenuItem[] {
  const items: MenuItem[] = [{ label: '详情和动态', key: 'details' }]
  const connected = !!channel?.connection
  if (usable(a, who)) {
    items.push({ label: connected ? '重新授权' : '授权', key: 'connect', disabled: a.status === 'disabled' })
    if (connected && channel?.targets) items.push({ label: `选择发布的${channel.targets}`, key: 'target' })
    items.push(a.paused ? { label: '恢复发布', key: 'resume' } : { label: '暂停发布', key: 'pause' })
    if (connected) items.push({ label: '断开授权', key: 'disconnect', disabled: !!a.lease })
  }
  if (who.isAdmin) {
    items.push(
      { label: '编辑名称和备注', key: 'edit' },
      { label: '授权成员', key: 'grants' },
      { label: a.status === 'disabled' ? '启用账号' : '停用账号', key: 'toggleDisabled' },
      { label: '删除账号', key: 'remove', disabled: !!a.lease },
    )
  }
  return items
}
