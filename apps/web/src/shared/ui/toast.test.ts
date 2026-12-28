import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import { currentToast, dismissToast, holdToast, toastDone, toastUndo } from './toast'

describe('toasts', () => {
  beforeEach(() => vi.useFakeTimers())
  afterEach(() => {
    dismissToast()
    vi.useRealTimers()
  })

  it('goes by itself', () => {
    toastDone('已保存')
    expect(currentToast.value?.text).toBe('已保存')
    vi.advanceTimersByTime(3500)
    expect(currentToast.value).toBeNull()
  })

  it('removes for good only after the time to take it back', () => {
    const commit = vi.fn()
    const undo = vi.fn()
    toastUndo('已移除', { commit, undo })
    vi.advanceTimersByTime(5000)
    expect(commit).not.toHaveBeenCalled()
    vi.advanceTimersByTime(1500)
    expect(commit).toHaveBeenCalledOnce()
    expect(undo).not.toHaveBeenCalled()
  })

  it('waits while somebody is on it', () => {
    const commit = vi.fn()
    toastUndo('已移除', { commit, undo: vi.fn() })
    holdToast(true)
    vi.advanceTimersByTime(60_000)
    expect(commit).not.toHaveBeenCalled()
    holdToast(false)
    vi.advanceTimersByTime(3500)
    expect(commit).toHaveBeenCalledOnce()
    holdToast(false)
    vi.advanceTimersByTime(10_000)
    expect(commit).toHaveBeenCalledOnce()
  })

  it('takes it back once, and then never removes', () => {
    const commit = vi.fn()
    const undo = vi.fn()
    toastUndo('已移除', { commit, undo })
    currentToast.value!.action!.run()
    vi.advanceTimersByTime(10_000)
    expect(undo).toHaveBeenCalledOnce()
    expect(commit).not.toHaveBeenCalled()
    expect(currentToast.value).toBeNull()
  })

  it('removes at once when another line replaces it or the page is left', () => {
    const first = vi.fn()
    toastUndo('已移除一个', { commit: first, undo: vi.fn() })
    toastDone('已保存')
    expect(first).toHaveBeenCalledOnce()

    const second = vi.fn()
    toastUndo('已移除两个', { commit: second, undo: vi.fn() })
    globalThis.dispatchEvent(new Event('pagehide'))
    dismissToast()
    expect(second).toHaveBeenCalledOnce()
  })
})
