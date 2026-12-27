import { computed, type ComputedRef } from 'vue'
import { useRoute } from 'vue-router'

/** The workspace of the page, which every workspace route of the API starts with. */
export function useWorkspaceId(): ComputedRef<string> {
  const route = useRoute()
  return computed(() => String(route.params.workspaceId))
}

/** Path parameters of a workspace route, with those of the record it is about. */
export function inWorkspace<T extends object = object>(workspaceId: string, more?: T): { path: { workspace_id: string } & T } {
  return { path: { workspace_id: workspaceId, ...(more as T) } }
}
