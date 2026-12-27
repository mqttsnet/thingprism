import { computed } from 'vue'
import { useRoute } from 'vue-router'

import { useSession } from './auth/session'
import { atLeast, type Role } from './navigation'
import { enabled, type Feature } from './workspaceFeatures'

/** The workspace in the current route, and what the user may do in it. */
export function useWorkspace() {
  const route = useRoute()
  const session = useSession()
  const workspaceId = computed(() => String(route.params.workspaceId))
  const workspace = computed(() => session.workspaces.find((w) => w.id === workspaceId.value))
  const role = computed(() => workspace.value?.role)
  /** Features the workspace has been given. */
  const features = computed(() => workspace.value?.features)
  /** Whether the member's role is at least `min`. */
  const can = (min: Role) => atLeast(role.value, min)
  /** Whether the workspace has `feature` on. */
  const has = (feature: Feature) => enabled(feature, features.value)
  /** Whether the member's role holds the permission `key` (`account.write`, `pool.use`…). */
  const allowed = (key: string) => workspace.value?.permissions.includes(key) ?? false
  /** Members and above change things; viewers only look. */
  const canEdit = computed(() => can('member'))
  const isAdmin = computed(() => can('admin'))
  return { workspaceId, workspace, role, features, can, has, allowed, canEdit, isAdmin }
}
