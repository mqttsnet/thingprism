import type { DesktopUpdateState } from './desktopUpdater'
import type { UpdateStatus } from './useUpdates'

/** What the about page says about updates, and the one button that goes on from there. */
export type UpdateView =
  | { is: 'unknown' | 'off' | 'checking' | 'latest' | 'installing' }
  | { is: 'failed'; code: string; text: string }
  /** `inApp`: the app can load and install it by itself; otherwise there is a command or an installer. */
  | { is: 'available'; version: string; inApp: boolean }
  | { is: 'loading'; version: string; percent: number | null }
  | { is: 'ready'; version: string }

type Desktop = Pick<DesktopUpdateState, 'phase' | 'version' | 'downloaded' | 'total' | 'unsupported'>

export function updateView(status: UpdateStatus | undefined, desktop: Desktop | null, checking: boolean): UpdateView {
  if (!status) return { is: 'unknown' }
  if (checking) return { is: 'checking' }
  if (!status.enabled) return { is: 'off' }
  const { latest } = status
  if (status.update_available && latest) {
    const { version } = latest
    // The shell only installs the version it found itself.
    const known = desktop && !desktop.unsupported && desktop.version === version ? desktop : null
    if (known?.phase === 'downloading') {
      return { is: 'loading', version, percent: known.total ? Math.min(100, Math.round((known.downloaded / known.total) * 100)) : null }
    }
    if (known?.phase === 'ready') return { is: 'ready', version }
    if (known?.phase === 'installing') return { is: 'installing' }
    return { is: 'available', version, inApp: known?.phase === 'available' }
  }
  if (status.error) return { is: 'failed', code: status.error.code, text: status.error.message }
  return { is: status.checked_at ? 'latest' : 'unknown' }
}

/** The command that updates an installation without an app: the new image, or the new source. */
export function updateCommand(status: Pick<UpdateStatus, 'deployment' | 'latest'>): string | null {
  if (status.deployment === 'docker') return 'docker compose pull && docker compose up -d'
  if (status.deployment === 'source' && status.latest) return `make update TAG=v${status.latest.version}`
  return null
}
