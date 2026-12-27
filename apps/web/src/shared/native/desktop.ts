import { currentShell, invokeDesktop } from './platform'

/** What only the desktop app can do. In a browser each answers that it cannot, and pages leave it out. */

export const inDesktopApp = () => currentShell() === 'desktop'

export const autostart = {
  read: () => invokeDesktop('autostart_get') as Promise<boolean>,
  write: (enabled: boolean) => invokeDesktop('autostart_set', { enabled }),
}

/** Whether closing the window leaves the app running in the tray. */
export const tray = {
  read: async () => ((await invokeDesktop('tray_get')) as { keepRunning: boolean }).keepRunning,
  write: (keepRunning: boolean) => invokeDesktop('tray_set', { keepRunning }),
}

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

/** A folder chosen in the system's own dialog; null when it was closed. */
export const pickFolder = (title: string, start?: string) => invokeDesktop('pick_folder', { title, start }) as Promise<string | null>
