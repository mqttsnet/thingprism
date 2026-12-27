import { useRouter, type RouteLocationRaw } from 'vue-router'

import { useVendors } from '@/features/accounts/vendors'
import { useWorkspaceId } from '@/shared/api/workspace'

import type { Source } from './activity'

const PAGES: Record<Source['kind'], string> = { window: 'instances', app: 'gateway', chat: 'chat' }

/** The logo of what uses an account, and the page it belongs to. */
export function useSourceLinks() {
  const router = useRouter()
  const workspaceId = useWorkspaceId()
  const { providerIcon } = useVendors()

  /** An official tool by its vendor's logo, an application by its own. */
  const iconOf = ({ tool }: Source) => (tool ? (providerIcon(tool) ?? tool) : undefined)

  function linkOf(source: Source): RouteLocationRaw | undefined {
    const name = PAGES[source.kind]
    if (!router.hasRoute(name)) return undefined
    return { name, params: { workspaceId: workspaceId.value }, query: source.kind === 'chat' ? { id: source.id } : undefined }
  }

  return { iconOf, linkOf }
}
