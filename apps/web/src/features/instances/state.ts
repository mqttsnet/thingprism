import type { Schemas } from '@/shared/api/client'
import { reasonText } from '@/shared/i18n/reasons'
import { t } from '@/shared/i18n/text'
import { durationText, sinceText } from '@/shared/lib/time'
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

/** What of its proxy stands in the way of a window. */
export type Cut = 'down' | 'changed'
export const cutOf = (proxy: string | undefined): Cut | undefined => (proxy === 'down' || proxy === 'changed' ? proxy : undefined)

/** Beside the state: for how long it runs, or what is in its way when it does not. */
export function windowDetail(w: Pick<Schemas['InstanceOut'], 'state' | 'state_reason' | 'started_at' | 'last_used_at' | 'verified'>, now: Date, cut?: Cut): string {
  if (w.state_reason) return reasonText(w.state_reason)
  if (cut && isOpen(w)) return t(cut === 'down' ? 'accountState.proxy_down' : 'accountState.exit_changed')
  if (isOpen(w)) return [w.started_at && durationText(w.started_at, now), w.verified && t('windows.verified')].filter(Boolean).join(' · ')
  if (w.state !== 'stopped') return ''
  return w.last_used_at ? t('windows.usedAt', { when: sinceText(w.last_used_at, now) }) : t('windows.neverStarted')
}

/** Of a window with somebody else's own account only the tool and its state are known: worth a row while it runs. */
export const isWorthShowing = (window: WithState & { theirs: boolean }) => !window.theirs || isLive(window)

export const SPACES: readonly Space[] = ['new', 'copy', 'original']
