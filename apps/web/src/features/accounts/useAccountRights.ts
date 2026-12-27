import { computed } from 'vue'

import { useWorkspace } from '@/app/useWorkspace'

import type { Account } from './api'

/**
 * Who may change an account: its keys are the workspace's and belong to who manages accounts; a sign-in
 * belongs to the person who made it, and nobody else has it in their list.
 */
export function useAccountRights() {
  const { allowed } = useWorkspace()
  const manages = computed(() => allowed('accounts.manage'))
  const uses = computed(() => allowed('accounts.use'))
  const mayChange = (account: Pick<Account, 'kind'>) => (account.kind === 'api' ? manages.value : uses.value)
  return { manages, uses, mayChange, mayPool: computed(() => allowed('pools.manage')) }
}
