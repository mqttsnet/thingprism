import { useQuery } from '@tanstack/vue-query'
import { computed } from 'vue'
import { useRouter } from 'vue-router'

import { vendor as vendorExtras } from '@/providers/registry'
import { api, unwrap, type Schemas } from '@/shared/api/client'
import { inWorkspace, useWorkspaceId } from '@/shared/api/workspace'
import { hasText, i18n, locale, t } from '@/shared/i18n/text'
import { hasIcon } from '@/shared/icons/sprite'
import { remember, rememberById } from '@/shared/lib/remember'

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
  /** A tool somebody added by a command: it is a vendor of its own here, with nothing but that tool. */
  added?: boolean
  /** One provider at most for each use. */
  work?: Provider
  chat?: Provider
  gateway?: Provider
}

/** Tools people add by a command (features/customTools) have ids of this form. */
export const isAdded = (providerId: string | null | undefined) => !!providerId?.startsWith('custom:')

/**
 * On the server all added tools have the same vendor. To people each is something by itself, with its own
 * name, so it counts as its own vendor in everything the pages show.
 */
export const ownVendor = <T extends { vendor_id: string }>(thing: T, providerId: string): T =>
  isAdded(providerId) ? { ...thing, vendor_id: providerId } : thing

/** Vendors with what they offer, in the server's order; ones that offer nothing are left out. */
export function groupVendors(vendors: readonly Schemas['VendorOut'][], providers: readonly Provider[], canChat = true): VendorInfo[] {
  const added = providers
    .filter((p) => isAdded(p.id))
    .map((tool): VendorInfo => ({ id: tool.id, name: tool.name, icon: 'run', region: 'intl', added: true, work: tool }))
  const known = [...vendors]
    .sort((a, b) => a.order - b.order)
    .map((vendor) => {
      const of = (use: Use) => providers.find((p) => p.vendor_id === vendor.id && p.use === use && !isAdded(p.id))
      return { id: vendor.id, name: vendor.name, icon: vendor.icon, region: vendor.region, work: of('work'), chat: canChat ? of('chat') : undefined, gateway: of('gateway') }
    })
    .filter((v) => v.work || v.chat || v.gateway)
  return [...known, ...added]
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

/** The providers with their names in the interface language, so that no page has to think of it. */
const inWords = remember((providers: readonly Provider[] | undefined, language: string): readonly Provider[] =>
  (providers ?? []).map((p) => {
    const key = `providerNames.${p.id}`
    return i18n.global.te(key, language) ? { ...p, name: i18n.global.t(key, {}, { locale: language }) } : p
  }),
)

/** Every row asks for these; they change only with the lists they come from. */
const grouped = remember((vendors: readonly Schemas['VendorOut'][] | undefined, providers: readonly Provider[] | undefined, canChat: boolean) =>
  groupVendors(vendors ?? [], providers ?? [], canChat),
)
const vendorsById = rememberById<VendorInfo>()
const providersById = rememberById<Provider>()

/** Whether a vendor is meant by what somebody types: its name, that of its tool or site, or an older one. */
export function calledSo(vendor: VendorInfo, words: string): boolean {
  const wanted = words.trim().toLowerCase()
  const products = [vendor.work, vendor.chat].filter((p) => !!p)
  const names = [vendorName(vendor), vendor.name, vendor.id, ...products.flatMap((p) => [p.name, ...(vendorExtras(p.id).alsoCalled ?? [])])]
  return names.some((name) => name.toLowerCase().includes(wanted))
}

type Named = Pick<Provider, 'name' | 'desktop_name'>
/** How a tool is opened. A desktop app that is not called like its tool goes by its own name: 「ChatGPT 桌面版」. */
export const modeText = (provider: Named | undefined, mode: string): string =>
  mode === 'desktop' && provider?.desktop_name ? t('windows.app', { app: provider.desktop_name }) : t(`windows.mode.${mode}`)
/** The tool and how it is opened: 「Codex · 命令行」, 「ChatGPT 桌面版（Codex）」. */
export const openedText = (provider: Named, mode: string): string =>
  mode === 'desktop' && provider.desktop_name
    ? t('windows.appOf', { app: provider.desktop_name, tool: provider.name })
    : `${provider.name} · ${modeText(provider, mode)}`

/** A tool that connects directly whatever it is told, so an account with a proxy cannot be used with it. */
export const ignoresProxy = (provider: Pick<Provider, 'kind' | 'supports'> | undefined) => provider?.kind === 'tool' && !provider.supports.includes('proxy')
/** Said where a proxy is chosen, before a start is refused for it. */
export const ignoresProxyText = (provider: Pick<Provider, 'name'>) => t('accounts.ignoresProxy', { tool: provider.name })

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
    queryFn: async () => (await unwrap(api.GET('/api/workspaces/{workspace_id}/providers', { params: inWorkspace(workspaceId.value) }))).map((p) => ownVendor(p, p.id)),
    staleTime: Infinity,
  })
  const named = computed(() => inWords(providers.data.value, locale.value))
  const list = computed(() => grouped(vendors.data.value, named.value, canChat))
  const byId = computed(() => vendorsById(list.value))
  const providerById = computed(() => providersById(named.value))
  return {
    vendors: list,
    vendorById: byId,
    providers: named,
    providerById,
    /** A provider's name, or its id while the list is loading. */
    providerName: (id: string | null | undefined) => (id ? (providerById.value.get(id)?.name ?? id) : ''),
    /** With which tool a window works, and how that is opened. */
    openedWith: (id: string, mode: string) => openedText(providerById.value.get(id) ?? { name: id, desktop_name: '' }, mode),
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
