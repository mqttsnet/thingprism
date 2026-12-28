import { ref, watch, type Ref } from 'vue'

import type { Instance } from '@/features/instances/api'
import { api, unwrap } from '@/shared/api/client'
import { inWorkspace } from '@/shared/api/workspace'

/**
 * What a program wrote before it ended right at its start. Its computer keeps it for ten minutes; here it is
 * kept only by whoever shows it, so not through a query, whose answers stay in the page's cache.
 */
export const fetchLastWords = async (workspaceId: string, instanceId: string): Promise<string | null> => {
  const { text } = await unwrap(api.GET('/api/workspaces/{workspace_id}/instances/{instance_id}/last-words', { params: inWorkspace(workspaceId, { instance_id: instanceId }) }))
  return text?.trim() || null
}

/** Whether there is something to read about a window that did not open. The words themselves are let go. */
export function useSaidSomething(workspaceId: () => string, window: () => Instance): Readonly<Ref<boolean>> {
  const said = ref(false)
  watch(
    () => [window().id, window().state, window().trace_id] as const,
    async ([id, state, trace]) => {
      said.value = false
      if (state !== 'failed') return
      const some = await fetchLastWords(workspaceId(), id).then(Boolean, () => false)
      if (window().id === id && window().trace_id === trace) said.value = some
    },
    { immediate: true },
  )
  return said
}
