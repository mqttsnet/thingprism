import type { Schemas } from '@/shared/api/client'
import type { Tone } from '@/shared/ui/StatusDot.vue'

/** People read 「窗口」; the code calls it an instance, as the server does. */
export type InstanceState = Schemas['InstanceOut']['state']
export type Fix = NonNullable<Schemas['InstanceOut']['fix']>
export type Space = Schemas['InstanceOut']['space']
export type OpenMode = Schemas['InstanceOut']['open_mode']

export const STATE_TONES: Record<InstanceState, Tone> = {
  stopped: 'off',
  preparing: 'busy',
  launching: 'busy',
  running: 'ok',
  waiting: 'warn',
  switching: 'busy',
  stopping: 'busy',
  failed: 'warn',
  unknown: 'off',
}

type WithState = { state: InstanceState }

export const isBusy = ({ state }: WithState) => STATE_TONES[state] === 'busy'
export const isOpen = ({ state }: WithState) => state === 'running' || state === 'waiting'
/** Whether stopping it would end something. */
export const isLive = (instance: WithState) => isOpen(instance) || isBusy(instance)

/** Of a window with somebody else's own account only the tool and its state are known: worth a row while it runs. */
export const isWorthShowing = (window: WithState & { theirs: boolean }) => !window.theirs || isLive(window)

export const SPACES: readonly Space[] = ['new', 'copy', 'original']
