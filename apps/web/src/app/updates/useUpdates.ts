import { useMutation, useQuery, useQueryClient } from '@tanstack/vue-query'
import { defineStore } from 'pinia'
import { computed, ref } from 'vue'

import { useSession } from '@/app/auth/session'
import { api, unwrap, type Schemas } from '@/shared/api/client'

export type UpdateStatus = Schemas['UpdateStatus']
export type UpdateSettings = Schemas['UpdateSettingsIn']

const KEY = ['updates'] as const

export const INTERVALS: UpdateSettings['interval'][] = ['daily', 'weekly', 'off']

/** A failed check in the reader's language (the server's message is Chinese). */
export function updateErrorText(t: (key: string) => string, te: (key: string) => boolean, error: Schemas['UpdateError']) {
  const key = `updates.error.${error.code}`
  return te(key) ? t(key) : error.message
}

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
