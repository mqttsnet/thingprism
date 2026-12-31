import type { Ref } from 'vue'

import { useLiveQueries } from '@/shared/live'

/**
 * Which lists are asked for again when something in an area changed: its own, and those that show a
 * part of it. The names are the areas of `list.changed` and the first part of the queries' keys.
 */
const LISTS: Record<string, readonly string[]> = {
  accounts: ['accounts', 'pools', 'instances'],
  pools: ['pools', 'pool-events', 'accounts'],
  proxies: ['proxies', 'accounts'],
  instances: ['instances', 'conversations', 'pools', 'accounts'],
  conversations: ['conversations'],
  devices: ['devices', 'instances', 'custom-tools', 'providers'],
  usage: ['usage', 'team'],
  workspace: ['team', 'members', 'invitations'],
  gateway: ['gateway', 'gateway-apps', 'gateway-models', 'gateway-requests'],
  moves: ['moves', 'todo'],
  toolkit: ['toolkit', 'toolkit-item', 'toolkit-sources'],
}

/** Once, in the frame: many parts of a page show the same list. */
export function useLiveLists(workspaceId: Readonly<Ref<string>>): void {
  for (const [area, lists] of Object.entries(LISTS)) {
    useLiveQueries({ what: [area], keys: () => lists.map((list) => [list, workspaceId.value]) })
  }
}
