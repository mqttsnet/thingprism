import { currentShell, invokeDesktop } from './platform'

/**
 * System notifications (macOS Notification Center, Windows notifications, Linux desktop notifications)
 * and the number on the app's icon, the same way in every shell:
 *
 * - browser: the Web Notifications API. Browsers offer it only on HTTPS or localhost, and ask once.
 * - desktop: the shell's own commands (apps/desktop/src-tauri/src/notices/), which use the current API of
 *   each system. The event `thingprism:notice` says that something was clicked; the shell keeps what it
 *   was until the page takes it.
 * - phones: none yet.
 */
export type SystemNotificationSupport = 'supported' | 'insecure' | 'unsupported'
/** `refused`: the system lets this copy of the app send none at all, whatever the user allows. */
export type SystemNotificationPermission = 'granted' | 'denied' | 'default' | 'refused'

export interface SystemNotice {
  /** One with the same id replaces the other. */
  id: string
  title: string
  /** Whose it is: a line of its own on a Mac, small print on Windows. */
  subtitle?: string
  body?: string
  sound?: boolean
  /** Where a click leads, for a click after the app was started again. */
  link?: string
  /** The to-do behind it, for the same reason. */
  matter?: string
  /** What it is about: those with the same one lie on one stack. */
  thread?: string
  /** At most two. The desktop app only: a browser has none for a page. */
  buttons?: readonly { id: string; label: string }[]
  /** A small PNG (./pictures.ts). */
  picture?: Blob
  /** It takes the place of another one without disturbing anybody. */
  quiet?: boolean
}

/** What was clicked. */
export interface NoticeClick {
  id: string
  link: string
  matter?: string
  /** One of its buttons, or the notification itself. */
  button?: string | null
}
type ClickHandler = (click: NoticeClick) => void

const CLICKED = 'thingprism:notice'
const handlers = new Set<ClickHandler>()
const shown = new Map<string, Notification>()

function api(): typeof Notification | undefined {
  return (globalThis as { Notification?: typeof Notification }).Notification
}

const inDesktop = () => currentShell() === 'desktop'
const known = (value: unknown): SystemNotificationPermission =>
  value === 'granted' || value === 'denied' || value === 'refused' ? value : 'default'

function support(): SystemNotificationSupport {
  if (inDesktop()) return 'supported'
  if (!api() || currentShell() === 'mobile') return 'unsupported'
  return globalThis.isSecureContext ? 'supported' : 'insecure'
}

/** What the system says now; the user may have changed it in its settings. */
async function permission(): Promise<SystemNotificationPermission> {
  if (support() !== 'supported') return 'default'
  return inDesktop() ? known(await invokeDesktop('notice_permission').catch(() => undefined)) : known(api()?.permission)
}

/** Have the system ask the user. It does so once; afterwards only its settings change anything. */
async function request(): Promise<SystemNotificationPermission> {
  if (support() !== 'supported') return 'default'
  try {
    return known(await (inDesktop() ? invokeDesktop('notice_request') : api()!.requestPermission()))
  } catch {
    return 'default'
  }
}

/** Show one now. Returns whether the system took it. */
async function show(notice: SystemNotice): Promise<boolean> {
  if ((await permission()) !== 'granted') return false
  const { id, title, subtitle = '', body = '', sound = false, link = '', matter = '', thread = '', buttons = [], quiet = false } = notice
  try {
    if (inDesktop()) {
      const picture = notice.picture ? [...new Uint8Array(await notice.picture.arrayBuffer())] : []
      await invokeDesktop('notice_show', { notice: { id, title, subtitle, body, sound, link, matter, thread, buttons, picture, quiet } })
      return true
    }
    if (quiet) {
      close([id]) // a browser would bring it up again
      return true
    }
    const icon = notice.picture ? URL.createObjectURL(notice.picture) : '/favicon.svg'
    // It has been read by then; kept, every notification would hold its picture for as long as the page is open.
    if (notice.picture) setTimeout(() => URL.revokeObjectURL(icon), 60_000)
    const one = new (api()!)([title, subtitle].filter(Boolean).join(' · '), { body, tag: id, icon, silent: !sound })
    one.onclick = () => {
      globalThis.focus()
      close([id])
      for (const handler of handlers) handler({ id, link, matter })
    }
    one.onclose = () => shown.delete(id)
    shown.set(id, one)
    return true
  } catch {
    return false
  }
}

/** Take back what needs nobody any more. */
function close(ids: readonly string[]): void {
  if (!ids.length) return
  if (inDesktop()) void invokeDesktop('notice_close', { ids }).catch(() => undefined)
  for (const id of ids) {
    shown.get(id)?.close()
    shown.delete(id)
  }
}

/** Be told of clicks, also of the one that started the desktop app. */
function onClick(handler: ClickHandler): () => void {
  handlers.add(handler)
  if (!inDesktop()) return () => handlers.delete(handler)
  /** All that wait: two buttons may be pressed before the page gets to it. */
  const take = async () => {
    for (;;) {
      const click = await invokeDesktop('notice_clicked').catch(() => null)
      if (!click) return
      handler(click as NoticeClick)
    }
  }
  globalThis.addEventListener(CLICKED, take)
  void take()
  return () => {
    handlers.delete(handler)
    globalThis.removeEventListener(CLICKED, take)
  }
}

/** The system's own page for this app's notifications. Only the desktop app can open it. */
const openSettings = () => invokeDesktop('notice_settings')

/** The number on the Dock or taskbar icon (desktop app; installed web app); 0 clears it. */
async function setBadge(count: number): Promise<void> {
  try {
    if (inDesktop()) {
      await invokeDesktop('plugin:window|set_badge_count', { label: 'main', value: count > 0 ? count : undefined })
      return
    }
    const nav = globalThis.navigator as Navigator & {
      setAppBadge?: (count?: number) => Promise<void>
      clearAppBadge?: () => Promise<void>
    }
    if (count > 0) await nav.setAppBadge?.(count)
    else await nav.clearAppBadge?.()
  } catch {
    // Not every system has a badge (Windows, some Linux desktops, a browser tab).
  }
}

export const systemNotifications = { support, permission, request, show, close, onClick, openSettings, setBadge }
