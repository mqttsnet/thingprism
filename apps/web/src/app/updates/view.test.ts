import { describe, expect, it } from 'vitest'

import type { UpdateStatus } from './useUpdates'
import { updateCommand, updateView } from './view'

const status = (fields: Partial<UpdateStatus> = {}) =>
  ({ enabled: true, update_available: false, latest: null, error: null, checked_at: '2026-12-27T10:00:00Z', deployment: 'desktop', ...fields }) as UpdateStatus
const newer = status({ update_available: true, latest: { version: '0.1.1' } as UpdateStatus['latest'] })
const shell = { phase: 'available' as const, version: '0.1.1', downloaded: 0, total: null, unsupported: null }

describe('what is said about updates', () => {
  it('without a new version', () => {
    expect(updateView(undefined, null, false)).toEqual({ is: 'unknown' })
    expect(updateView(status(), null, true)).toEqual({ is: 'checking' })
    expect(updateView(status(), null, false)).toEqual({ is: 'latest' })
    expect(updateView(status({ checked_at: null }), null, false)).toEqual({ is: 'unknown' })
    expect(updateView(status({ enabled: false }), null, false)).toEqual({ is: 'off' })
    expect(updateView(status({ error: { code: 'timeout', message: '超时' } }), null, false)).toMatchObject({ is: 'failed', code: 'timeout' })
  })

  it('follows the desktop app from found to installing', () => {
    expect(updateView(newer, shell, false)).toEqual({ is: 'available', version: '0.1.1', inApp: true })
    expect(updateView(newer, { ...shell, phase: 'downloading', downloaded: 30, total: 120 }, false)).toEqual({ is: 'loading', version: '0.1.1', percent: 25 })
    expect(updateView(newer, { ...shell, phase: 'ready' }, false)).toEqual({ is: 'ready', version: '0.1.1' })
    expect(updateView(newer, { ...shell, phase: 'installing' }, false)).toEqual({ is: 'installing' })
  })

  it('leaves it to the installers when the app cannot do it, or found another version', () => {
    expect(updateView(newer, null, false)).toMatchObject({ is: 'available', inApp: false })
    expect(updateView(newer, { ...shell, unsupported: 'package-manager' }, false)).toMatchObject({ inApp: false })
    expect(updateView(newer, { ...shell, version: '0.1.0', phase: 'ready' }, false)).toMatchObject({ is: 'available', inApp: false })
  })

  it('has a command where there is no app to do it', () => {
    expect(updateCommand({ ...newer, deployment: 'docker' })).toContain('docker compose pull')
    expect(updateCommand({ ...newer, deployment: 'source' })).toBe('make update TAG=v0.1.1')
    expect(updateCommand(newer)).toBeNull()
  })
})
