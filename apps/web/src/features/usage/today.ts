import { computed, ref, type Ref } from 'vue'

import type { Account } from '@/features/accounts/api'

import { useUsage, type Days } from './api'

/** Tokens an account has used since midnight, all of its logins together; `undefined` while nobody knows. */
export function useTokensToday(wanted?: Readonly<Ref<boolean>>) {
  const usage = useUsage(ref<Days>(1), undefined, wanted)
  const byLogin = computed(() => new Map((usage.data.value?.by_account ?? []).map((row) => [row.id, row.total.total])))
  return (account: Pick<Account, 'logins'>): number | undefined =>
    usage.data.value && account.logins.reduce((sum, login) => sum + (byLogin.value.get(login.account_id) ?? 0), 0)
}
