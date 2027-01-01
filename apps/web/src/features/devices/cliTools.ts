import type { Account } from '@/features/accounts/api'
import { isAdded, type Provider } from '@/features/accounts/vendors'
import type { Schemas } from '@/shared/api/client'

import type { Device } from './api'

export type DeviceSystem = 'macos' | 'windows' | 'linux'
export type DeviceTool = Schemas['DeviceTool']
export type ToolPackage = Schemas['ToolPackage']

const ALL_PROTOCOLS = ['chat', 'messages', 'responses'] as const

/** Map a device's free-form OS string (e.g. "macOS 15.2", "Windows 11", "Ubuntu") to our system key. */
export function deviceSystem(os: string | null | undefined): DeviceSystem {
  const lower = (os ?? '').toLowerCase()
  if (lower.includes('mac') || lower.includes('darwin')) return 'macos'
  if (lower.includes('win')) return 'windows'
  return 'linux'
}

/** Protocols an API account speaks, honoring explicit `options.speaks` when configured. */
export function accountProtocols(
  account: Pick<Account, 'kind' | 'options'>,
  provider: Pick<Provider, 'gateway_protocols'> | undefined,
): string[] {
  if (account.kind !== 'api') return []
  const speaks = typeof account.options?.speaks === 'string' ? account.options.speaks : ''
  if (speaks === 'auto') return [...ALL_PROTOCOLS]
  if (speaks) return [speaks]
  return provider?.gateway_protocols ?? []
}

/** Official CLI tools that can accept this API account directly via one-click config switching. */
export function compatibleCliProviders(
  account: Pick<Account, 'kind' | 'options'>,
  accountProvider: Pick<Provider, 'gateway_protocols'> | undefined,
  providers: readonly Provider[],
): Provider[] {
  const protocols = new Set(accountProtocols(account, accountProvider))
  if (!protocols.size) return []
  return providers.filter(
    (p) =>
      p.kind === 'tool' &&
      !isAdded(p.id) &&
      (p.cli_switch_protocols ?? []).some((proto) => protocols.has(proto)),
  )
}

/** Active API accounts whose protocol is accepted by the given CLI tool. */
export function compatibleAccounts(
  cliProvider: Pick<Provider, 'cli_switch_protocols'>,
  accounts: readonly Account[],
  providerById: ReadonlyMap<string, Provider>,
): Account[] {
  const wanted = new Set(cliProvider.cli_switch_protocols ?? [])
  if (!wanted.size) return []
  return accounts.filter((account) => {
    if (account.kind !== 'api' || account.status === 'paused') return false
    return accountProtocols(account, providerById.get(account.provider)).some((p) => wanted.has(p))
  })
}

/** What was being installed at the last look and is not any more: how it ended has to be said. */
export function endedSince(before: readonly ToolPackage[], now: readonly ToolPackage[]): ToolPackage[] {
  const went = new Set(before.filter((p) => p.state === 'running').map((p) => p.provider))
  return now.filter((p) => p.state !== 'running' && went.has(p.provider))
}

/** An upgrade failed, and another version is there by now: whoever upgraded it another way is not told of it any more. */
export function overtaken(failed: Pick<ToolPackage, 'version'>, here: string | null): boolean {
  return !!failed.version && !!here && failed.version !== here
}

export interface InstalledCliRow {
  provider: Provider
  cli: DeviceTool | null
  desktop: DeviceTool | null
  version: string | null
  path: string | null
  /** There is a newer one of the command line tool. */
  newerVersion: string | null
  /** The fixed command installed this copy, so it upgrades it. Any other it would leave alone and install a second one. */
  upgradable: boolean
  homepage: string
  canSwitch: boolean
  activeBaseUrl: string | null
  activeModel: string | null
  /** For small tasks, where that is another one. */
  activeSmallModel: string | null
  activeManaged: boolean
  activeConfigPath: string | null
}

export interface AvailableCliRow {
  provider: Provider
  installCmd: string
  homepage: string
}

/** Partition official CLI tools into installed (with version & path) and platform-supported not yet installed. */
export function splitCliTools(
  device: Pick<Device, 'os' | 'tools'>,
  providers: readonly Provider[],
): { installed: InstalledCliRow[]; available: AvailableCliRow[] } {
  const system = deviceSystem(device.os)
  const byProvider = new Map<string, { cli: DeviceTool | null; desktop: DeviceTool | null }>()
  for (const tool of device.tools) {
    const slot = byProvider.get(tool.provider) ?? { cli: null, desktop: null }
    if (tool.mode === 'cli') slot.cli = tool
    else if (tool.mode === 'desktop') slot.desktop = tool
    byProvider.set(tool.provider, slot)
  }

  const official = providers.filter((p) => p.kind === 'tool' && !isAdded(p.id) && p.open_modes.includes('cli'))
  const installed: InstalledCliRow[] = []
  const available: AvailableCliRow[] = []

  for (const provider of official) {
    const found = byProvider.get(provider.id)
    if (found?.cli || found?.desktop) {
      installed.push({
        provider,
        cli: found.cli,
        desktop: found.desktop,
        version: found.cli?.version ?? found.desktop?.version ?? null,
        path: found.cli?.path ?? found.desktop?.path ?? null,
        newerVersion: found.cli?.newer_version ?? null,
        upgradable: found.cli?.installed_by === 'command' && !!provider.cli_upgrade?.[system],
        homepage: provider.homepage ?? '',
        canSwitch: (provider.cli_switch_protocols?.length ?? 0) > 0,
        activeBaseUrl: found.cli?.active_base_url ?? null,
        activeModel: found.cli?.active_model ?? null,
        activeSmallModel: found.cli?.active_small_model ?? null,
        activeManaged: found.cli?.active_managed ?? false,
        activeConfigPath: found.cli?.active_config_path ?? null,
      })
    } else {
      available.push({
        provider,
        installCmd: provider.cli_install?.[system] ?? '',
        homepage: provider.homepage ?? '',
      })
    }
  }
  return { installed, available }
}
