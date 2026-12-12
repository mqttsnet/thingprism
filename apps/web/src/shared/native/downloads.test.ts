import { describe, expect, it, vi } from 'vitest'

import { onDownloadFinished } from './downloads'

function finish(detail: unknown) {
  globalThis.dispatchEvent(new CustomEvent('thingprism:download', { detail }))
}

describe('onDownloadFinished', () => {
  it('passes on what the desktop shell reports, and stops when asked', () => {
    const handler = vi.fn()
    const stop = onDownloadFinished(handler)
    finish({ ok: true, name: 'report (1).md', path: '/Users/me/Downloads/report (1).md' })
    finish({ ok: false, name: null, path: null })
    stop()
    finish({ ok: true, name: 'later.md', path: null })
    expect(handler.mock.calls).toEqual([
      [{ ok: true, name: 'report (1).md', path: '/Users/me/Downloads/report (1).md' }],
      [{ ok: false, name: null, path: null }],
    ])
  })

  it('ignores events it cannot read', () => {
    const handler = vi.fn()
    const stop = onDownloadFinished(handler)
    finish(null)
    finish({ name: 'x' })
    stop()
    expect(handler).not.toHaveBeenCalled()
  })
})
