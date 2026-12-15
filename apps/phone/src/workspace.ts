import { defineStore } from 'pinia'
import { computed, ref } from 'vue'

import { useSession } from '@/app/auth/session'
import { atLeast, type Role } from '@/app/roles'
import { enabled, type Feature } from '@/app/workspaceFeatures'

const KEY = 'thingprism.phone.workspace'

function stored(): string | null {
  try {
    return globalThis.localStorage?.getItem(KEY) ?? null
  } catch {
    return null
  }
}

/** The workspace the phone app shows, chosen in 我的 (or by a link's `?w=`) and kept on this phone. */
export const useCurrentWorkspace = defineStore('phone-workspace', () => {
  const session = useSession()
  const chosen = ref<string | null>(stored())

  const workspace = computed(
    () => session.workspaces.find((w) => w.id === chosen.value) ?? session.workspaces[0] ?? null,
  )
  const id = computed(() => workspace.value?.id ?? '')
  const role = computed(() => workspace.value?.role ?? null)

  function choose(workspaceId: string): void {
    chosen.value = workspaceId
    try {
      globalThis.localStorage?.setItem(KEY, workspaceId)
    } catch {
      // Kept for this visit only.
    }
  }

  /** The member's role is at least `min` here. */
  function can(min: Role): boolean {
    return atLeast(role.value, min)
  }

  /** The workspace has been given `feature`. */
  function has(feature: Feature): boolean {
    return enabled(feature, workspace.value?.features)
  }

  return { workspace, id, role, choose, can, has }
})
