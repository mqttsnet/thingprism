import { currentShell, invokeDesktop } from './platform'

/**
 * System notifications (macOS Notification Center, Windows toasts, Linux desktop notifications)
 * and the app badge, the same way in every shell:
 *
 * - browser: the Web Notifications API. Browsers offer it only on HTTPS or localhost, and ask once.
 * - desktop: `tauri-plugin-notification` replaces `window.Notification` with one that posts through
 *   the operating system, so the same calls work. It asks nothing in the app: the user manages it in
 *   the system settings. The badge goes on the Dock or taskbar icon.
 * - phones (later): local notifications in the foreground, push in the background (docs/notifications.md).
 */
export type SystemNotificationSupport = 'supported' | 'insecure' | 'unsupported'
export type SystemNotificationPermission = 'granted' | 'denied' | 'default'

export interface SystemNotice {
  title: string
  body?: string
  /** Notices with the same tag replace each other (in browsers), so two open tabs show one. */
  tag?: string
  /** Browsers only; the desktop app comes to the front when its notification is clicked. */
  onClick?: () => void
}

function api(): typeof Notification | undefined {
  return (globalThis as { Notification?: typeof Notification }).Notification
}

function support(): SystemNotificationSupport {
  // The phone apps have no system notifications yet (push is a later step, docs/mobile-apps.md).
  if (!api() || currentShell() === 'mobile') return 'unsupported'
  if (currentShell() === 'desktop') return 'supported'
  return globalThis.isSecureContext ? 'supported' : 'insecure'
}

function permission(): SystemNotificationPermission {
  const value = support() === 'supported' ? api()?.permission : undefined
  return value === 'granted' || value === 'denied' ? value : 'default'
}

/** Ask for permission (a browser prompt; the desktop app answers by itself). */
async function request(): Promise<SystemNotificationPermission> {
  const notification = api()
  if (!notification || support() !== 'supported') return 'default'
  try {
    const result = await notification.requestPermission()
    return result === 'granted' || result === 'denied' ? result : 'default'
  } catch {
    // An older desktop app that does not allow notifications yet refuses the call.
    return 'default'
  }
}

/** Show a notice now. Returns whether it went out. */
function show(notice: SystemNotice): boolean {
  const Notice = api()
  if (!Notice || permission() !== 'granted') return false
  const desktop = currentShell() === 'desktop'
  try {
    const shown = new Notice(notice.title, {
      body: notice.body,
      ...(desktop ? {} : { tag: notice.tag, icon: '/favicon.svg' }),
    })
    if (!desktop && notice.onClick) {
      shown.onclick = () => {
        globalThis.focus()
        notice.onClick?.()
        shown.close()
      }
    }
    return true
  } catch {
    return false
  }
}

/** The number on the Dock or taskbar icon (desktop app; installed web app); 0 clears it. */
async function setBadge(count: number): Promise<void> {
  try {
    if (currentShell() === 'desktop') {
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

export const systemNotifications = { support, permission, request, show, setBadge }
