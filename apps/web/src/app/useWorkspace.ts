import { computed } from 'vue'
import { useRoute } from 'vue-router'

import { useSession } from './auth/session'
import { atLeast, type Role } from './navigation'

/** The workspace in the current route, and what the user may do in it. */
export function useWorkspace() {
  const route = useRoute()
  const session = useSession()
  const workspaceId = computed(() => String(route.params.workspaceId))
  const workspace = computed(() => session.workspaces.find((w) => w.id === workspaceId.value))
  const role = computed(() => workspace.value?.role)
  /** Whether the member's role is at least `min`. */
  const can = (min: Role) => atLeast(role.value, min)
  /** Editors and above create works, edit drafts and manage assets; viewers only read. */
  const canEdit = computed(() => can('editor'))
  const isAdmin = computed(() => can('admin'))
  return { workspaceId, workspace, role, can, canEdit, isAdmin }
}
