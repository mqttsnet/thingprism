import type { Provider } from '@/features/accounts/vendors'

import type { Instance, InstanceCreate, InstanceUpdate } from './api'
import { bindingBody, bindingFrom, bindingKey } from './bindings'
import type { OpenMode, Space } from './state'
import { bindingOf, type WindowRequest } from './windowForm'

/** The settings of a window while they are filled in; an empty string is 「not chosen」. */
export interface WindowFields {
  provider: string
  name: string
  workingDir: string
  binding: string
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
  binding: '',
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
  if (request.kind === 'new') return { ...NEW, provider: request.provider ?? '', binding: bindingKey(request.binding) }
  const { instance: w } = request
  return {
    provider: w.provider,
    name: w.name,
    workingDir: w.working_dir,
    binding: bindingKey(bindingOf(w)),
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

/** Ways to open a tool, the ones known to work first; one that is not is shown, but not offered. */
export function openModes(provider: Provider | undefined): { mode: OpenMode; usable: boolean }[] {
  const modes = (provider?.open_modes ?? []).map((mode) => ({ mode, usable: !provider?.unproven?.[mode] }))
  return [...modes.filter((m) => m.usable), ...modes.filter((m) => !m.usable)]
}

/** The last part of a folder names the window when nobody does. */
export function nameFrom(path: string): string {
  return path.split(/[\\/]/).filter((part) => part && part !== '~').at(-1) ?? ''
}

export type Problem = 'folder' | 'binding'

export function problemOf(fields: WindowFields): Problem | null {
  if (!fields.workingDir.trim()) return 'folder'
  return fields.binding ? null : 'binding'
}

const shared = (f: WindowFields) => ({
  working_dir: f.workingDir.trim(),
  open_mode: f.openMode,
  proxy_id: f.proxyId || null,
  terminal: f.openMode === 'cli' ? f.terminal || null : null,
  args: f.args.trim(),
  share: f.share,
})

export function createBody(f: WindowFields, fallbackName: string): InstanceCreate {
  return {
    ...shared(f),
    ...bindingBody(bindingFrom(f.binding)),
    name: f.name.trim() || nameFrom(f.workingDir) || fallbackName,
    provider: f.provider,
    device_id: f.deviceId || null,
    space: f.space,
    copy_from: f.space === 'copy' ? f.copyFrom || null : null,
    remember: false,
    temporary: false,
    start: true,
  }
}

export function updateBody(f: WindowFields, window: Instance): InstanceUpdate {
  const same = f.binding === bindingKey(bindingOf(window))
  return { ...shared(f), name: f.name.trim() || window.name, ...(same ? {} : bindingBody(bindingFrom(f.binding))) }
}
