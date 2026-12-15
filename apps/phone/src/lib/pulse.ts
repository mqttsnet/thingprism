import { useQuery } from '@tanstack/vue-query'
import { computed } from 'vue'

import { fetchPulse } from '@/features/notifications/api'

import { useCurrentWorkspace } from '../workspace'

/** Unread notifications and the announcements in force, every 30 seconds (the web app's pulse). */
export function usePulse() {
  const current = useCurrentWorkspace()
  return useQuery({
    queryKey: computed(() => ['phone-pulse', current.id]),
    queryFn: () => fetchPulse(current.id, null),
    enabled: computed(() => !!current.id),
    refetchInterval: 30_000,
  })
}
