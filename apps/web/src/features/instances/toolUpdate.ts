import type { Device } from '@/features/devices/api'

import type { Instance } from './api'
import type { Fix } from './state'

type Computer = Pick<Device, 'tools' | 'packages'>
type Stuck = Pick<Instance, 'fix' | 'provider' | 'state_reason'>

/** The step that solves it now. A window keeps saying that its tool is too old after the tool was updated: then it only has to be started. */
export function stepFor(window: Stuck, computer: Computer | undefined): Fix {
  if (window.fix !== 'tool_update') return window.fix ?? 'retry'
  const was = window.state_reason?.params?.here
  const is = computer?.tools.find((tool) => tool.provider === window.provider && tool.mode === 'cli')?.version
  return was && is && was !== is ? 'retry' : 'tool_update'
}

export const isUpdating = (window: Stuck, computer: Computer | undefined): boolean =>
  window.fix === 'tool_update' && !!computer?.packages.some((p) => p.provider === window.provider && p.state === 'running')
