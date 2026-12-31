import { daysLeft } from '@/shared/lib/time'

import type { Account } from './api'
import { isCooling } from './filters'
import { accountState, type StateContext } from './state'

export type HealthKind = 'sign_in' | 'proxy' | 'expired' | 'cooling' | 'low'

export interface HealthFinding {
  key: string
  account: Account
  kind: HealthKind
  severity: 'error' | 'warn'
  daysLeft?: number
}

export interface HealthReport {
  totalAccounts: number
  healthyAccounts: number
  findings: HealthFinding[]
  coolingAccounts: Account[]
}

const SOON_DAYS = 7
const KIND_ORDER: Record<HealthKind, number> = {
  sign_in: 0,
  proxy: 1,
  expired: 2,
  cooling: 3,
  low: 4,
}

/** Diagnose active accounts into concise, actionable health findings for one-click repair. */
export function diagnoseAccounts(accounts: readonly Account[], context: StateContext): HealthReport {
  const active = accounts.filter((a) => a.status !== 'paused')
  const findings: HealthFinding[] = []
  const affected = new Set<string>()
  const coolingAccounts: Account[] = []

  for (const account of active) {
    const state = accountState(account, context)
    if (state.code === 'needs_login') {
      findings.push({ key: `${account.id}:sign_in`, account, kind: 'sign_in', severity: 'error' })
      affected.add(account.id)
    }
    if (state.code === 'proxy_down' || state.code === 'exit_changed' || state.code === 'proxy_gone') {
      findings.push({ key: `${account.id}:proxy`, account, kind: 'proxy', severity: 'error' })
      affected.add(account.id)
    }
    const left = daysLeft(account.expires_on, context.now)
    if (left !== null && left <= SOON_DAYS) {
      findings.push({
        key: `${account.id}:expired`,
        account,
        kind: 'expired',
        severity: left < 0 ? 'error' : 'warn',
        daysLeft: left,
      })
      affected.add(account.id)
    }
    if (isCooling(account, context.now)) {
      findings.push({ key: `${account.id}:cooling`, account, kind: 'cooling', severity: 'warn' })
      coolingAccounts.push(account)
      affected.add(account.id)
    }
    if (state.code === 'used_up' || state.code === 'low') {
      findings.push({ key: `${account.id}:low`, account, kind: 'low', severity: 'warn' })
      affected.add(account.id)
    }
  }

  findings.sort((a, b) => KIND_ORDER[a.kind] - KIND_ORDER[b.kind] || a.account.name.localeCompare(b.account.name))
  return {
    totalAccounts: active.length,
    healthyAccounts: active.length - affected.size,
    findings,
    coolingAccounts,
  }
}
