import { shallowReactive } from 'vue'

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

/** What has come of a page: nothing yet, something, or nothing for so long that somebody has to be told. */
export type Arrival = 'waiting' | 'here' | 'silent'

/** Which pages had something to show, over a reload of ours: the shell keeps them, and tells it only once. */
interface Memory {
  read: () => string[]
  write: (ids: string[]) => void
}

type Invoke = (command: string, args?: Record<string, unknown>) => Promise<unknown>

/** As long as the shell gives a page when it opens. It does not count again when somebody tries again. */
const ARRIVES_WITHIN = 20_000
const NOTHING: EmbeddedSupport = { native: false, timezone: false, locale: false }
/** What the bar offers, in its order; after the last comes the first. */
export const ZOOMS = [100, 110, 125, 90] as const
export const nextZoom = (now: number): number => ZOOMS[(ZOOMS.indexOf(now as (typeof ZOOMS)[number]) + 1) % ZOOMS.length]!

export function createEmbedded(invoke: Invoke, inApp: () => boolean, memory: Memory = { read: () => [], write: () => undefined }) {
  let support: Promise<EmbeddedSupport> | undefined
  /** Views the shell has for us. The server decides which stay; `keepOnly` takes the others away. */
  const known = new Set<string>()
  const arrivals = shallowReactive(new Map<string, Arrival>(memory.read().map((id) => [id, 'here'])))
  const titles = shallowReactive(new Map<string, string>())
  /** The page that should be seen. An answer of the shell may come when that is already another one. */
  let front: string | undefined
  /** The shell answers in its own time; what is asked later must also happen later. */
  let last: Promise<unknown> = Promise.resolve()

  function inTurn<T>(work: () => Promise<T>): Promise<T> {
    const next = last.then(work, work)
    last = next.catch(() => undefined)
    return next
  }

  function arrived(id: string, what: Arrival | undefined) {
    if (what) arrivals.set(id, what)
    else arrivals.delete(id)
    memory.write([...arrivals].filter(([, each]) => each === 'here').map(([each]) => each))
  }

  const away = (id: string) => inTurn(async () => (known.has(id) && front !== id ? invoke('web_view_hide', { id }) : undefined))

  return {
    support: (): Promise<EmbeddedSupport> => {
      support ??= inApp() ? (invoke('web_view_support') as Promise<EmbeddedSupport>).catch(() => NOTHING) : Promise.resolve(NOTHING)
      return support
    },
    arrival: (id: string): Arrival => arrivals.get(id) ?? 'waiting',
    title: (id: string): string => titles.get(id) ?? '',
    /** What the shell tells of a page, whichever one is looked at. */
    heard(event: EmbeddedEvent) {
      if (event.type === 'title' && typeof event.title === 'string') {
        if (event.title.trim()) titles.set(event.id, event.title.trim())
        return
      }
      if (event.type !== 'state') return
      if (!event.failed) arrived(event.id, 'here')
      else if (arrivals.get(event.id) !== 'here') arrived(event.id, 'silent')
    },
    /**
     * Opens the page there, or brings back the one that is open. For an already-loaded view this takes a
     * single atomic `web_view_show` IPC (place + reveal new tab BEFORE hiding the old tab), so switching
     * back and forth feels like native browser tabs with zero flash and zero DOM loss.
     */
    show(id: string, bounds: Rectangle) {
      front = id
      return inTurn(async () => {
        if (known.has(id) && arrivals.get(id) === 'here') {
          if (front === id) await invoke('web_view_show', { id, bounds })
          return
        }
        // Nobody should type into the page of one account under the name of another.
        if (arrivals.get(id) !== 'here' && known.size > 0) await invoke('web_view_hide', { id: null })
        try {
          await invoke('web_view_open', { id, bounds })
          known.add(id)
        } catch (error) {
          await invoke('web_view_hide', { id: null })
          throw error
        }
        if (front !== id) await invoke('web_view_hide', { id })
        else if (arrivals.get(id) === 'here') await invoke('web_view_show', { id, bounds })
        else await invoke('web_view_hide', { id: null })
      })
    },
    move: (id: string, bounds: Rectangle) => inTurn(async () => (known.has(id) ? invoke('web_view_bounds', { id, bounds }) : undefined)),
    hide(id: string) {
      if (front === id) front = undefined
      return away(id)
    },
    /**
     * Another account is looked at. Showing its page takes this one away in the same moment; hiding this one
     * first would let our own page flash through. Only where there is nothing to show yet, it goes by itself.
     */
    leave(id: string) {
      if (front === id) front = undefined
      setTimeout(() => {
        if (front === undefined || arrivals.get(front) !== 'here') void away(id)
      })
    },
    /** Nothing had come: once more from the beginning. */
    async retry(id: string) {
      arrived(id, 'waiting')
      setTimeout(() => arrivals.get(id) === 'waiting' && arrived(id, 'silent'), ARRIVES_WITHIN)
      await inTurn(() => invoke('web_view_go', { id, action: 'reload' }))
    },
    reload: (id: string) => inTurn(() => invoke('web_view_go', { id, action: 'reload' })),
    back: (id: string) => inTurn(() => invoke('web_view_go', { id, action: 'back' })),
    forward: (id: string) => inTurn(() => invoke('web_view_go', { id, action: 'forward' })),
    home: (id: string) => inTurn(() => invoke('web_view_go', { id, action: 'home' })),
    zoom: (id: string, percent: number) => inTurn(() => invoke('web_view_zoom', { id, percent })),
    detach: (id: string, title: string) => inTurn(() => invoke('web_view_detach', { id, title })),
    attach: (id: string, bounds: Rectangle) => inTurn(() => invoke('web_view_attach', { id, bounds })),
    /** The server closed some: too many were open, or the account is gone. */
    keepOnly: (open: ReadonlySet<string>) =>
      inTurn(async () => {
        for (const id of [...known].filter((each) => !open.has(each))) {
          known.delete(id)
          titles.delete(id)
          arrived(id, undefined)
          await invoke('web_view_close', { id })
        }
      }),
  }
}

export type Embedded = ReturnType<typeof createEmbedded>
const KEY = 'tp.pages-here'
export const embedded = createEmbedded(invokeDesktop, () => currentShell() === 'desktop', {
  read: () => (sessionStorage.getItem(KEY) ?? '').split(' ').filter(Boolean),
  write: (ids) => sessionStorage.setItem(KEY, ids.join(' ')),
})
onEmbedded(embedded.heard)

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
