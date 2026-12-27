import { useQuery } from '@tanstack/vue-query'
import { computed } from 'vue'
import { useRouter } from 'vue-router'

import { api, unwrap, type Schemas } from '@/shared/api/client'
import { inWorkspace, useWorkspaceId } from '@/shared/api/workspace'
import { hasText, t } from '@/shared/i18n/text'
import { hasIcon } from '@/shared/icons/sprite'

/**
 * People think in vendors: one account at one vendor, used for its coding tool and for its chat
 * page. A vendor's providers say what it can be used for; no page knows a vendor by name.
 */
export type Provider = Schemas['ProviderOut']
export type Use = Provider['use']

export interface VendorInfo {
  id: string
  name: string
  icon: string
  /** Where it is at home; 添加账号 lists them apart. */
  region: Schemas['VendorOut']['region']
  /** One provider at most for each use. */
  work?: Provider
  chat?: Provider
  gateway?: Provider
}

/** Vendors with what they offer, in the server's order; ones that offer nothing are left out. */
export function groupVendors(vendors: readonly Schemas['VendorOut'][], providers: readonly Provider[], canChat = true): VendorInfo[] {
  return [...vendors]
    .sort((a, b) => a.order - b.order)
    .map((vendor) => {
      const of = (use: Use) => providers.find((p) => p.vendor_id === vendor.id && p.use === use)
      return { id: vendor.id, name: vendor.name, icon: vendor.icon, region: vendor.region, work: of('work'), chat: canChat ? of('chat') : undefined, gateway: of('gateway') }
    })
    .filter((v) => v.work || v.chat || v.gateway)
}

/** The logo of a tool: its own where there is one, else that of its vendor. */
export function toolIcon(provider: Pick<Provider, 'icon' | 'vendor_id'>, vendors: ReadonlyMap<string, { icon: string }>): string | undefined {
  return hasIcon(provider.icon) ? provider.icon : vendors.get(provider.vendor_id)?.icon
}

/** A vendor's name in the interface language. */
export function vendorName(vendor: Pick<VendorInfo, 'id' | 'name'>): string {
  const key = `vendorNames.${vendor.id}`
  return hasText(key) ? t(key) : vendor.name
}

export function useVendors() {
  // The chat page is a part of its own; without it nothing offers to chat.
  const canChat = useRouter().hasRoute('chat')
  const workspaceId = useWorkspaceId()
  const vendors = useQuery({
    queryKey: ['vendors', workspaceId],
    queryFn: () => unwrap(api.GET('/api/workspaces/{workspace_id}/vendors', { params: inWorkspace(workspaceId.value) })),
    staleTime: Infinity,
  })
  const providers = useQuery({
    queryKey: ['providers', workspaceId],
    queryFn: () => unwrap(api.GET('/api/workspaces/{workspace_id}/providers', { params: inWorkspace(workspaceId.value) })),
    staleTime: Infinity,
  })
  const list = computed(() => groupVendors(vendors.data.value ?? [], providers.data.value ?? [], canChat))
  const byId = computed(() => new Map(list.value.map((v) => [v.id, v])))
  const providerById = computed(() => new Map((providers.data.value ?? []).map((p) => [p.id, p])))
  return {
    vendors: list,
    vendorById: byId,
    providers: computed(() => providers.data.value ?? []),
    providerById,
    /** A provider's name, or its id while the list is loading. */
    providerName: (id: string | null | undefined) => (id ? (providerById.value.get(id)?.name ?? id) : ''),
    providerIcon: (id: string | null | undefined) => {
      const provider = id ? providerById.value.get(id) : undefined
      return provider && toolIcon(provider, byId.value)
    },
    vendorIcon: (id: string) => byId.value.get(id)?.icon,
    vendorLabel: (id: string) => {
      const vendor = byId.value.get(id)
      return vendor ? vendorName(vendor) : id
    },
  }
}
