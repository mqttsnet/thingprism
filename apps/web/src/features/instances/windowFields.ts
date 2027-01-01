import type { Provider } from '@/features/accounts/vendors'
import type { Device } from '@/features/devices/api'
import { deviceSystem } from '@/features/devices/cliTools'

import type { Instance, InstanceCreate, InstanceUpdate } from './api'
import { bindingBody, bindingFrom, bindingKey } from './bindings'
import type { OpenMode, Space } from './state'
import { bindingOf, type WindowRequest } from './windowForm'

/** The settings of a window while they are filled in; an empty string is 「not chosen」. */
export interface WindowFields {
  provider: string
  name: string
  workingDir: string
  /** No folder of one's own: one that goes a week after the window was last open. */
  temporary: boolean
  /** Open this folder with this account from now on. */
  remember: boolean
  binding: string
  /** With an API key or the gateway: the model it asks for, and one for small tasks. */
  model: string
  smallModel: string
  openMode: OpenMode
  space: Space
  copyFrom: string
  deviceId: string
  proxyId: string
  terminal: string
  args: string
  share: boolean
}

const NEW: WindowFields = {
  provider: '',
  name: '',
  workingDir: '',
  temporary: false,
  remember: true,
  binding: '',
  model: '',
  smallModel: '',
  openMode: 'cli',
  space: 'new',
  copyFrom: '',
  deviceId: '',
  proxyId: '',
  terminal: '',
  args: '',
  share: true,
}

/** What the sheet starts with. */
export function fieldsFor(request: WindowRequest): WindowFields {
  if (request.kind === 'new') return { ...NEW, provider: request.provider ?? '', binding: bindingKey(request.binding), deviceId: request.deviceId ?? NEW.deviceId }
  const { instance: w } = request
  return {
    provider: w.provider,
    name: w.name,
    workingDir: w.working_dir,
    temporary: w.temporary,
    remember: false,
    binding: bindingKey(bindingOf(w)),
    model: w.model ?? '',
    smallModel: w.small_model ?? '',
    openMode: w.open_mode,
    space: w.space,
    copyFrom: w.copy_from ?? '',
    deviceId: w.device_id ?? '',
    proxyId: w.proxy_id ?? '',
    terminal: w.terminal ?? '',
    args: w.args,
    share: w.share,
  }
}

/**
 * Ways to open a tool: the ones the computer has first, then the others known to work. One that is not
 * is shown, but not offered.
 */
export function openModes(provider: Provider | undefined, computer?: Pick<Device, 'tools'> & { os?: string | null }): { mode: OpenMode; usable: boolean }[] {
  const has = (mode: OpenMode) => computer?.tools.some((x) => x.provider === provider?.id && x.mode === mode) ?? false
  const all = [...(provider?.open_modes ?? [])].sort((a, b) => Number(has(b)) - Number(has(a)))
  const works = (mode: OpenMode) => !provider?.unproven?.[mode] || (computer && provider.proven_on?.[mode]?.includes(deviceSystem(computer.os)))
  const modes = all.map((mode) => ({ mode, usable: !!works(mode) }))
  return [...modes.filter((m) => m.usable), ...modes.filter((m) => !m.usable)]
}

/** The last part of a folder names the window when nobody does. */
export function nameFrom(path: string): string {
  return path.split(/[\\/]/).filter((part) => part && part !== '~').at(-1) ?? ''
}

export type Problem = 'folder' | 'binding' | 'model' | 'nobody'

/** `service`: it works with an API key or the gateway, and `needsModel`: the tool has to be told a model then. `nobody`: no account is in that pool. */
export function problemOf(fields: WindowFields, { service = false, needsModel = false, nobody = false } = {}): Problem | null {
  if (!fields.temporary && !fields.workingDir.trim()) return 'folder'
  if (!fields.binding) return 'binding'
  if (nobody) return 'nobody'
  return service && needsModel && !fields.model.trim() ? 'model' : null
}

const shared = (f: WindowFields) => ({
  open_mode: f.openMode,
  proxy_id: f.proxyId || null,
  terminal: f.openMode === 'cli' ? f.terminal || null : null,
  args: f.args.trim(),
  share: f.share,
  // For a window with an account the server passes over them.
  model: f.model.trim() || null,
  small_model: f.smallModel.trim() || null,
})

/** The terminal somebody usually wants, where the computer has it; empty: that computer's own. */
export const usualTerminal = (computer: Pick<Device, 'terminals'> | undefined, wanted: string) => (computer?.terminals.some((x) => x.id === wanted) ? wanted : '')

export function createBody(f: WindowFields, fallbackName: string): InstanceCreate {
  return {
    ...shared(f),
    working_dir: f.temporary ? '' : f.workingDir.trim(),
    ...bindingBody(bindingFrom(f.binding)),
    name: f.name.trim() || (f.temporary ? '' : nameFrom(f.workingDir)) || fallbackName,
    provider: f.provider,
    device_id: f.deviceId || null,
    space: f.space,
    copy_from: f.space === 'copy' ? f.copyFrom || null : null,
    remember: f.remember && !f.temporary,
    temporary: f.temporary,
    start: true,
  }
}

export function updateBody(f: WindowFields, window: Instance): InstanceUpdate {
  const same = f.binding === bindingKey(bindingOf(window))
  return {
    ...shared(f),
    // A temporary folder is moved, not renamed (「存到文件夹」).
    ...(f.temporary ? {} : { working_dir: f.workingDir.trim() }),
    name: f.name.trim() || window.name,
    ...(same ? {} : bindingBody(bindingFrom(f.binding))),
  }
}
