import { computed, onScopeDispose, ref } from 'vue'

/**
 * In-app updates of the desktop app. The shell (apps/desktop/src-tauri/src/update.rs) downloads the
 * release for this installation, checks its signature, stops the bundled server, installs over the
 * current app and starts the new version. It grants this page four commands and nothing else; the
 * download goes on in the shell while the dialog is closed, so the page only reads its state.
 *
 * In a browser, in an older desktop app without these commands, or in a copy that cannot update
 * itself (deb and rpm installs, a Mac app opened from the disk image), `inApp` stays false and the
 * dialog offers the installers instead.
 */
export type DesktopUpdatePhase =
  | 'idle'
  | 'checking'
  | 'up-to-date'
  | 'available'
  | 'downloading'
  | 'ready'
  | 'installing'

/** The step that failed: looking for the update, downloading, checking the signature, stopping the
 * bundled server, installing, or starting the server again. */
export type DesktopUpdateStage = 'check' | 'download' | 'verify' | 'stop' | 'install' | 'restart'

export interface DesktopUpdateState {
  /** Why this copy cannot update itself (`unsigned`, `package-manager`, `read-only`, `not-installed`). */
  unsupported: string | null
  installer: string | null
  currentVersion: string
  phase: DesktopUpdatePhase
  /** The version the last check found, when it is newer. */
  version: string | null
  downloaded: number
  total: number | null
  error: { stage: DesktopUpdateStage; message: string } | null
}

interface TauriInternals {
  invoke: (command: string, args?: Record<string, unknown>) => Promise<unknown>
}

function shell(): TauriInternals | undefined {
  return (globalThis as { __TAURI_INTERNALS__?: TauriInternals }).__TAURI_INTERNALS__
}

/** The desktop shell injects `__TAURI_INTERNALS__` into the page it loads from the bundled server. */
export function inDesktopShell(): boolean {
  return shell() !== undefined
}

const POLL_MS = 300

export function useDesktopUpdater() {
  const state = ref<DesktopUpdateState | null>(null)
  /** The shell refused the commands: an older desktop app, which has no in-app updates. */
  const refused = ref(false)
  let timer: ReturnType<typeof setInterval> | undefined

  async function call(command: string): Promise<DesktopUpdateState | null> {
    const tauri = shell()
    if (!tauri || refused.value) return null
    try {
      state.value = (await tauri.invoke(command)) as DesktopUpdateState
    } catch {
      refused.value = true
      state.value = null
    }
    follow()
    return state.value
  }

  /** Keep reading the state while the shell downloads, so the progress moves. */
  function follow() {
    const busy = state.value?.phase === 'downloading' || state.value?.phase === 'checking'
    if (busy && timer === undefined) {
      timer = setInterval(() => void call('update_state'), POLL_MS)
    } else if (!busy && timer !== undefined) {
      clearInterval(timer)
      timer = undefined
    }
  }

  /**
   * Find out whether `version` (the release the dialog describes) can be installed in place: read
   * the shell's state, and look for the update unless the shell already knows it.
   */
  async function prepare(version: string) {
    const current = await call('update_state')
    if (!current || current.unsupported) return
    const known = current.version === version && current.phase !== 'idle' && current.phase !== 'up-to-date'
    if (!known && current.phase !== 'checking') await call('update_check')
  }

  const supported = computed(() => Boolean(state.value && !state.value.unsupported))

  /** The shell can install exactly this version. */
  function inApp(version: string | undefined) {
    const s = state.value
    return Boolean(s && !s.unsupported && version && s.version === version && s.phase !== 'up-to-date')
  }

  onScopeDispose(() => {
    if (timer !== undefined) clearInterval(timer)
  })

  return {
    state,
    refused,
    supported,
    inApp,
    prepare,
    download: () => call('update_download'),
    /** The app closes and opens the new version; this resolves only when the install failed. */
    install: () => call('update_install'),
  }
}
