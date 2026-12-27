/**
 * Where the web UI runs: a browser, the desktop app (Tauri) or the phone apps (apps/mobile). Features
 * never ask this themselves; they use the capabilities in this folder, which pick the right way on each.
 */
export type Shell = 'browser' | 'desktop' | 'mobile'

interface TauriInternals {
  invoke: (command: string, args?: Record<string, unknown>) => Promise<unknown>
}

function internals(): TauriInternals | undefined {
  return (globalThis as { __TAURI_INTERNALS__?: TauriInternals }).__TAURI_INTERNALS__
}

/**
 * The desktop shell injects `__TAURI_INTERNALS__` into the page it loads from the bundled server. The
 * phone apps add "ThingPrismApp" to the user agent: Android gives remote pages no native bridge.
 */
export function currentShell(): Shell {
  if (internals()) return 'desktop'
  return /\bThingPrismApp\b/.test(globalThis.navigator?.userAgent ?? '') ? 'mobile' : 'browser'
}

/**
 * Call a command of the desktop shell. The shell grants the page only a few (see
 * apps/desktop/src-tauri/src/commands.rs); anything else is refused.
 */
export function invokeDesktop(command: string, args?: Record<string, unknown>): Promise<unknown> {
  const tauri = internals()
  return tauri ? tauri.invoke(command, args) : Promise.reject(new Error('not in the desktop app'))
}

/** `mac`, `windows` or `linux`, for wording such as where the system notification settings are. */
export function operatingSystem(): 'mac' | 'windows' | 'linux' | 'other' {
  const platform = `${globalThis.navigator?.platform ?? ''} ${globalThis.navigator?.userAgent ?? ''}`
  if (/Mac/i.test(platform)) return 'mac'
  if (/Win/i.test(platform)) return 'windows'
  if (/Linux|X11/i.test(platform)) return 'linux'
  return 'other'
}
