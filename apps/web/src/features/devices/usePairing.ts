import { computed, onScopeDispose, shallowRef } from 'vue'

import { attempt } from '@/shared/api/attempt'
import { api, unwrap, type Schemas } from '@/shared/api/client'
import { inWorkspace, useWorkspaceId } from '@/shared/api/workspace'
import { t } from '@/shared/i18n/text'

const LOOK_MS = 2_000

/**
 * One code for one computer: made when the dialog opens, asked about until a computer has used it, and
 * withdrawn when the dialog closes before that.
 */
export function usePairing(onUsed: (deviceId: string | null) => void) {
  const workspaceId = useWorkspaceId()
  const pairing = shallowRef<Schemas['PairingOut'] | null>(null)
  const state = shallowRef<Schemas['PairingState']['state'] | null>(null)
  const busy = shallowRef(false)
  let timer: ReturnType<typeof setTimeout> | undefined

  const at = (id: string) => ({ params: inWorkspace(workspaceId.value, { pairing_id: id }) })

  async function look(id: string) {
    const answer = await unwrap(api.GET('/api/workspaces/{workspace_id}/devices/pairing/{pairing_id}', at(id))).catch(() => null)
    if (pairing.value?.id !== id) return
    if (answer) state.value = answer.state
    if (answer?.state === 'used') return onUsed(answer.device_id ?? null)
    if (answer?.state !== 'over') timer = setTimeout(() => void look(id), LOOK_MS)
  }

  async function start() {
    stop()
    busy.value = true
    const made = await attempt(unwrap(api.POST('/api/workspaces/{workspace_id}/devices/pairing', { params: inWorkspace(workspaceId.value) })), t('common.failed'))
    busy.value = false
    if (!made) return
    pairing.value = made.value
    state.value = 'waiting'
    timer = setTimeout(() => void look(made.value.id), LOOK_MS)
  }

  function stop() {
    clearTimeout(timer)
    const { value } = pairing
    const waits = state.value === 'waiting'
    pairing.value = state.value = null
    if (value && waits) void unwrap(api.DELETE('/api/workspaces/{workspace_id}/devices/pairing/{pairing_id}', at(value.id))).catch(() => undefined)
  }
  onScopeDispose(stop)

  return { pairing, over: computed(() => state.value === 'over'), busy, start, stop }
}
