import { currentShell, invokeDesktop } from './platform'

/** What only the desktop app can do. In a browser each answers that it cannot, and pages leave it out. */

export const inDesktopApp = () => currentShell() === 'desktop'

export const autostart = {
  read: () => invokeDesktop('autostart_get') as Promise<boolean>,
  write: (enabled: boolean) => invokeDesktop('autostart_set', { enabled }),
}

/** A line of the tray's menu; without an ID it only says something. */
export interface TrayRow {
  id: string | null
  label: string
}

export interface TrayContent {
  language: string
  /** With a line between them. */
  groups: TrayRow[][]
  /** What to ask before quitting; null when nothing would be interrupted. */
  quitting: { title: string; text: string; yes: string; no: string } | null
}

/** Whether closing the window leaves the app running in the tray, and what its menu says. */
export const tray = {
  read: async () => ((await invokeDesktop('tray_get')) as { keepRunning: boolean }).keepRunning,
  write: (keepRunning: boolean) => invokeDesktop('tray_set', { keepRunning }),
  fill: (content: TrayContent) => invokeDesktop('tray_fill', { content }),
}

/** Hears when the tray's menu opens and which of its rows was chosen. Returns the function that stops it. */
export function onTray(handlers: { opened: () => void; chosen: (row: string) => void }): () => void {
  const listener = (event: Event) => {
    const detail = (event as CustomEvent<{ opened?: unknown; row?: unknown } | null>).detail
    if (detail?.opened === true) handlers.opened()
    if (typeof detail?.row === 'string') handlers.chosen(detail.row)
  }
  globalThis.addEventListener('thingprism:tray', listener)
  return () => globalThis.removeEventListener('thingprism:tray', listener)
}

/**
 * Hears that a link from outside opens one of our pages. Without anybody listening the shell loads the page,
 * and what is open in the window is gone. Returns the function that stops it.
 */
export function onOpenPage(open: (path: string) => void): () => void {
  const listener = (event: Event) => {
    const path = (event as CustomEvent<{ path?: unknown } | null>).detail?.path
    if (typeof path !== 'string' || !path.startsWith('/') || path.startsWith('//')) return
    event.preventDefault()
    open(path)
  }
  globalThis.addEventListener('thingprism:open', listener)
  return () => globalThis.removeEventListener('thingprism:open', listener)
}

/**
 * On one's own computer the app lets its owner in by itself, as at its start. True: it is on its way to `next`.
 * False: somebody has to sign in.
 */
export const letIn = async (next: string): Promise<boolean> =>
  inDesktopApp() && ((await invokeDesktop('window_let_in', { next }).catch(() => false)) as boolean)

/** The title bar and the first moment of the next start in our colours; null follows the system. */
export const showLook = (dark: boolean | null) => invokeDesktop('window_look', { dark })

export type SizeChange = 'larger' | 'smaller' | 'normal'

/** Hears 放大, 缩小 and 实际大小 of the menu at the top of the screen (macOS). Returns the function that stops it. */
export function onSize(change: (how: SizeChange) => void): () => void {
  const listener = (event: Event) => {
    const how = (event as CustomEvent<{ change?: unknown } | null>).detail?.change
    if (how === 'larger' || how === 'smaller' || how === 'normal') change(how)
  }
  globalThis.addEventListener('thingprism:size', listener)
  return () => globalThis.removeEventListener('thingprism:size', listener)
}

/** Brings the app's window up, also from the tray. */
export const showWindow = () => invokeDesktop('window_show')

export interface IdentityCheck {
  available: boolean
  /** What the system calls it: Touch ID, Windows Hello… */
  name: string | null
}

export async function identityCheck(): Promise<IdentityCheck> {
  if (!inDesktopApp()) return { available: false, name: null }
  return (await invokeDesktop('identity_available')) as IdentityCheck
}

/** Ask the system whether it is really the owner of this computer; false when they decline. */
export const confirmIdentity = (reason: string) => invokeDesktop('identity_confirm', { reason }) as Promise<boolean>

export interface AppLock {
  /** The system can say who sits here. */
  available: boolean
  /** Locks after five minutes without a touch. */
  on: boolean
  locked: boolean
}

/** 离开时锁定: the shell decides when, and asks the system before it opens again. */
export const appLock = {
  read: () => invokeDesktop('lock_get') as Promise<AppLock>,
  /** False when the owner did not confirm switching it off. */
  write: (on: boolean, reason: string) => invokeDesktop('lock_set', { on, reason }) as Promise<boolean>,
  open: (reason: string) => invokeDesktop('lock_open', { reason }) as Promise<boolean>,
}

/** Hears that the app was locked or opened. Returns the function that stops it. */
export function onLock(change: (locked: boolean) => void): () => void {
  const listener = (event: Event) => change((event as CustomEvent<{ locked?: unknown } | null>).detail?.locked === true)
  globalThis.addEventListener('thingprism:lock', listener)
  return () => globalThis.removeEventListener('thingprism:lock', listener)
}

/** Hears that a link offers something that the page can take. Returns the function that stops it. */
export function onLink(offered: () => void): () => void {
  globalThis.addEventListener('thingprism:link', offered)
  return () => globalThis.removeEventListener('thingprism:link', offered)
}

/** The link itself, once; null: there is none, the app is locked, or an older one knows no such links. */
export const takeLink = () => invokeDesktop('link_take').catch(() => null) as Promise<string | null>

/** A folder chosen in the system's own dialog; null when it was closed. */
export const pickFolder = (title: string, start?: string) => invokeDesktop('pick_folder', { title, start }) as Promise<string | null>
