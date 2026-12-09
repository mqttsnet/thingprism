import { useMessage } from 'naive-ui'
import { onBeforeUnmount, toValue, type MaybeRefOrGetter } from 'vue'

import { errorText } from '@/shared/api/client'

import { getSession, startSession, type Account, type BrowserSession } from './api'

const POLL_MS = 2000
/** The server drops a check that waited 30 minutes; stop watching a little after that. */
const GIVE_UP_MS = 32 * 60_000

const sleep = (ms: number) => new Promise((resolve) => setTimeout(resolve, ms))

/** What a finished check says, as a toast. */
export function checkOutcome(name: string, s: Pick<BrowserSession, 'status' | 'logged_in' | 'end_reason'>) {
  const reason = s.end_reason || ''
  if (s.status === 'failed') return { tone: 'error' as const, text: `「${name}」检查没有完成：${reason || '原因不明'}` }
  if (s.logged_in === true) return { tone: 'success' as const, text: `「${name}」登录正常` }
  if (s.logged_in === false) return { tone: 'warning' as const, text: `「${name}」登录已失效，需要重新登录` }
  return { tone: 'warning' as const, text: `「${name}」${reason || '没有看出是否已登录'}` }
}

/** Start a background login check and say how it went once the runner reports. The account list
 * shows the check meanwhile (``checking``), so leaving the page loses nothing but the toast. */
export function useLoginCheck(workspaceId: MaybeRefOrGetter<string>, changed: () => Promise<unknown>) {
  const message = useMessage()
  let alive = true
  onBeforeUnmount(() => (alive = false))

  async function watch(account: Account, sessionId: string) {
    const deadline = Date.now() + GIVE_UP_MS
    while (alive && Date.now() < deadline) {
      await sleep(POLL_MS)
      let s: BrowserSession
      try {
        s = await getSession(toValue(workspaceId), sessionId)
      } catch {
        continue
      }
      if (s.status !== 'closed' && s.status !== 'failed') continue
      if (!alive) return
      const outcome = checkOutcome(account.name, s)
      message[outcome.tone](outcome.text, { duration: 6000 })
      await changed()
      return
    }
  }

  return async function check(account: Account) {
    let session: BrowserSession
    try {
      session = await startSession(toValue(workspaceId), account.id, 'check')
    } catch (error) {
      message.error(errorText(error, '没有开始检查'))
      return
    }
    message.info(`正在后台检查「${account.name}」的登录状态，不会发布任何内容`)
    await changed()
    void watch(account, session.id)
  }
}
