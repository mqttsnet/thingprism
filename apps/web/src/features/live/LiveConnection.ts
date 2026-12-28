import { defineComponent, watch } from 'vue'

import { useSession } from '@/app/auth/session'
import { startLive } from '@/shared/live'

/** Holds the workspace's live connection as long as the shell is open. Pages listen with `shared/live`. */
export default defineComponent({
  props: { workspaceId: { type: String, required: true } },
  setup(props) {
    const session = useSession()
    watch(
      [() => props.workspaceId, () => session.user?.id] as const,
      ([workspaceId, userId], _before, onCleanup) => {
        if (userId) onCleanup(startLive(workspaceId, userId))
      },
      { immediate: true },
    )
    return () => null
  },
})
