import { useMutation, useQuery, useQueryClient } from '@tanstack/vue-query'
import { computed } from 'vue'

import { useSession } from '@/app/auth/session'
import { api, unwrap, type Schemas } from '@/shared/api/client'

export type UpdateStatus = Schemas['UpdateStatus']
export type UpdateSettings = Schemas['UpdateSettingsIn']

const KEY = ['updates'] as const

/**
 * The update check, for super admins (they are the ones who can update the installation). Others
 * get nothing: the query is not even sent.
 */
export function useUpdates() {
  const session = useSession()
  const client = useQueryClient()
  const allowed = computed(() => session.user?.platform_role === 'superadmin')
  const query = useQuery({
    queryKey: KEY,
    queryFn: () => unwrap(api.GET('/api/updates')),
    enabled: allowed,
    staleTime: 10 * 60_000,
    refetchInterval: 30 * 60_000,
  })
  const remember = (status: UpdateStatus) => client.setQueryData(KEY, status)
  const check = useMutation({ mutationFn: () => unwrap(api.POST('/api/updates/check')), onSuccess: remember })
  const save = useMutation({
    mutationFn: (body: UpdateSettings) => unwrap(api.PUT('/api/updates/settings', { body })),
    onSuccess: remember,
  })

  const status = computed(() => (allowed.value ? query.data.value : undefined))
  const available = computed(() => Boolean(status.value?.update_available))

  function settingsWith(change: Partial<UpdateSettings>): UpdateSettings | null {
    const s = status.value
    if (!s) return null
    return { interval: s.interval, channel: s.channel, skipped_version: s.skipped_version, ...change }
  }

  return { allowed, query, status, available, check, save, settingsWith }
}

/** Whether 设置 and 关于 carry a dot: the only sign of a new version, there is no dialog. */
export function useUpdateNotice() {
  return useUpdates().available
}
