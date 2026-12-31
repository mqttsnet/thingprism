import { useQuery, useQueryClient } from '@tanstack/vue-query'
import { computed } from 'vue'

import { useSession } from '@/app/auth/session'
import { useUpdates } from '@/app/updates/useUpdates'
import { api, unwrap, type Schemas } from '@/shared/api/client'
import type { Tone } from '@/shared/ui/StatusDot.vue'

/** Servers this computer is connected to. Asked of the app on this computer, by its super administrator. */
export type ConnectedServer = Schemas['ServerOut']
export type ServerLook = Schemas['ServerLook']

export const SERVER_TONES: Record<ConnectedServer['state'], Tone> = {
  connecting: 'busy',
  connected: 'ok',
  unreachable: 'warn',
  refused: 'error',
  ended: 'off',
}

export function useConnectedServers() {
  const session = useSession()
  const client = useQueryClient()
  const { status } = useUpdates()
  const query = useQuery({
    queryKey: ['connected-servers'],
    queryFn: () => unwrap(api.GET('/api/computer/servers')),
    // A server in Docker is no computer of somebody's and would refuse. What it runs as is told to the same person.
    enabled: computed(() => session.user?.platform_role === 'superadmin' && !!status.value && status.value.deployment !== 'docker'),
    retry: false,
    refetchInterval: (q) => (q.state.status === 'error' ? false : q.state.data?.some((s) => s.state === 'connecting') ? 2_000 : 20_000),
  })

  async function after<T>(work: Promise<T>): Promise<T> {
    const result = await work
    void client.invalidateQueries({ queryKey: ['connected-servers'] })
    return result
  }
  return {
    ...query,
    look: (link: string) => unwrap(api.POST('/api/computer/servers/look', { body: { link } })),
    join: (link: string) => after(unwrap(api.POST('/api/computer/servers', { body: { link } }))),
    leave: (id: string, forget: boolean) =>
      after(unwrap(api.DELETE('/api/computer/servers/{server_id}', { params: { path: { server_id: id }, query: { forget } } }))),
  }
}
