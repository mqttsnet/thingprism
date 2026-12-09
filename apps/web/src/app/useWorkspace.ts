import { computed } from 'vue'
import { useRoute } from 'vue-router'

import { useSession } from './auth/session'

const EDITING_ROLES = new Set(['owner', 'admin', 'operator', 'editor'])

/** The workspace in the current route, and what the user may do in it. */
export function useWorkspace() {
  const route = useRoute()
  const session = useSession()
  const workspaceId = computed(() => String(route.params.workspaceId))
  const workspace = computed(() => session.workspaces.find((w) => w.id === workspaceId.value))
  /** Editors and above create works, edit drafts and manage assets; viewers only read. */
  const canEdit = computed(() => EDITING_ROLES.has(workspace.value?.role ?? ''))
  return { workspaceId, workspace, canEdit }
}
