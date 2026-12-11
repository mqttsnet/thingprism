import { useMutation, useQuery, useQueryClient } from '@tanstack/vue-query'
import { defineStore } from 'pinia'
import { computed, ref } from 'vue'

import { useSession } from '@/app/auth/session'
import { api, unwrap, type Schemas } from '@/shared/api/client'

export type UpdateStatus = Schemas['UpdateStatus']
export type UpdateSettings = Schemas['UpdateSettingsIn']

const KEY = ['updates'] as const

export const INTERVAL_LABELS: Record<UpdateSettings['interval'], string> = {
  daily: '每天',
  weekly: '每周',
  off: '不自动检查',
}

export const DEPLOYMENT_LABELS: Record<UpdateStatus['deployment'], string> = {
  docker: 'Docker',
  desktop: '桌面版',
  source: '源码构建',
}

/**
 * The update check, for super admins (they are the ones who can update the installation). Others
 * get nothing: the query is not even sent.
 */
export function useUpdates() {
  const session = useSession()
  const client = useQueryClient()
  const allowed = computed(() => Boolean(session.user?.is_superadmin))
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

  async function skip(version: string | null) {
    const body = settingsWith({ skipped_version: version })
    if (body) await save.mutateAsync(body)
  }

  return { allowed, query, status, available, check, save, settingsWith, skip }
}

/** The 发现新版本 dialog is mounted once in the shell; the about page and the side entry open it. */
export const useUpdateDialog = defineStore('update-dialog', () => {
  const open = ref(false)
  return { open, show: () => (open.value = true), hide: () => (open.value = false) }
})

const PROMPTED_KEY = 'tp.updates.prompted'

/** Open the dialog by itself once per new version and browser; later only the side entry shows. */
export function promptOnce(version: string): boolean {
  try {
    if (globalThis.localStorage?.getItem(PROMPTED_KEY) === version) return false
    globalThis.localStorage?.setItem(PROMPTED_KEY, version)
    return true
  } catch {
    return false
  }
}
