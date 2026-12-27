import type { Schemas } from '@/shared/api/client'
import { reasonText } from '@/shared/i18n/reasons'
import { currentShell, invokeDesktop } from '@/shared/native/platform'

type Reason = Schemas['Reason']

/**
 * Official pages inside the desktop app. The shell lays a native view over a rectangle of this page; it
 * is not part of the page and lies above everything. So this side only says where it goes, and hides it
 * while something of ours has to be seen. It names a view by its id: how the view gets out is between the
 * shell and the server, and never passes through here.
 */
export interface Rectangle {
  x: number
  y: number
  width: number
  height: number
}

export interface EmbeddedSupport {
  native: boolean
  timezone: boolean
  locale: boolean
}

type Invoke = (command: string, args?: Record<string, unknown>) => Promise<unknown>

const NOTHING: EmbeddedSupport = { native: false, timezone: false, locale: false }
/** What the bar offers, in its order; after the last comes the first. */
export const ZOOMS = [100, 110, 125, 90] as const
export const nextZoom = (now: number): number => ZOOMS[(ZOOMS.indexOf(now as (typeof ZOOMS)[number]) + 1) % ZOOMS.length]!

export function createEmbedded(invoke: Invoke, inApp: () => boolean) {
  let support: Promise<EmbeddedSupport> | undefined
  /** Views the shell has for us. The server decides which stay; `keepOnly` takes the others away. */
  const known = new Set<string>()
  /** The shell answers in its own time; what is asked later must also happen later. */
  let last: Promise<unknown> = Promise.resolve()

  function inTurn<T>(work: () => Promise<T>): Promise<T> {
    const next = last.then(work, work)
    last = next.catch(() => undefined)
    return next
  }

  return {
    support: (): Promise<EmbeddedSupport> => {
      support ??= inApp() ? (invoke('web_view_support') as Promise<EmbeddedSupport>).catch(() => NOTHING) : Promise.resolve(NOTHING)
      return support
    },
    /** Opens the page there, or brings back the one that is open. Rejects with the shell's reason. */
    show: (id: string, bounds: Rectangle) =>
      inTurn(async () => {
        await invoke('web_view_open', { id, bounds })
        known.add(id)
        await invoke('web_view_show', { id })
      }),
    move: (id: string, bounds: Rectangle) => inTurn(async () => (known.has(id) ? invoke('web_view_bounds', { id, bounds }) : undefined)),
    hide: (id: string) => inTurn(async () => (known.has(id) ? invoke('web_view_hide', { id }) : undefined)),
    reload: (id: string) => inTurn(() => invoke('web_view_go', { id, action: 'reload' })),
    zoom: (id: string, percent: number) => inTurn(() => invoke('web_view_zoom', { id, percent })),
    detach: (id: string, title: string) => inTurn(() => invoke('web_view_detach', { id, title })),
    attach: (id: string, bounds: Rectangle) => inTurn(() => invoke('web_view_attach', { id, bounds })),
    /** The server closed some: too many were open, or the account is gone. */
    keepOnly: (open: ReadonlySet<string>) =>
      inTurn(async () => {
        for (const id of [...known].filter((each) => !open.has(each))) {
          known.delete(id)
          await invoke('web_view_close', { id })
        }
      }),
  }
}

export type Embedded = ReturnType<typeof createEmbedded>
export const embedded = createEmbedded(invokeDesktop, () => currentShell() === 'desktop')

/** The rectangle of an element as the shell counts it: from the corner of the page, in whole points. */
export function rectangleOf(element: Pick<Element, 'getBoundingClientRect'>): Rectangle {
  const { left, top, right, bottom } = element.getBoundingClientRect()
  const [x, y] = [Math.ceil(left), Math.ceil(top)]
  return { x, y, width: Math.max(0, Math.floor(right) - x), height: Math.max(0, Math.floor(bottom) - y) }
}

export interface EmbeddedEvent {
  type: 'state' | 'title' | 'attached'
  id: string
  loading?: boolean
  /** Nothing of the site has come for a while: the view stays white and says nothing by itself. */
  failed?: boolean
  title?: string
}

/** Why a view did not open: a reason of the server's in our words, or nothing where the shell itself failed. */
export function whyNot(error: unknown): string {
  const reason = error as { code?: unknown; text?: unknown } | null
  return typeof reason?.code === 'string' && typeof reason.text === 'string' ? reasonText(reason as Reason) : ''
}

/** What the shell tells about a view, until the returned function is called. */
export function onEmbedded(hear: (event: EmbeddedEvent) => void): () => void {
  const listener = (event: Event) => hear((event as CustomEvent<EmbeddedEvent>).detail)
  globalThis.addEventListener('thingprism:web-view', listener)
  return () => globalThis.removeEventListener('thingprism:web-view', listener)
}
