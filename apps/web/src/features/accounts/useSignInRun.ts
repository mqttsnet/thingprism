import { computed, onScopeDispose, shallowRef } from 'vue'

import { attempt } from '@/shared/api/attempt'
import { t } from '@/shared/i18n/text'

import { useAccountApi, type SignIn, type SignInCreate } from './api'

const POLL_MS = 1500
const OVER: readonly SignIn['state'][] = ['done', 'failed', 'cancelled']

/**
 * One sign-in while it runs. The official program on the computer does the work; this starts it,
 * asks how far it is, hands over what was pasted, and stops it when nobody waits for it any more.
 */
export function useSignInRun(onDone: (signIn: SignIn) => void) {
  const api = useAccountApi()
  const current = shallowRef<SignIn | null>(null)
  const busy = shallowRef(false)
  let timer: ReturnType<typeof setTimeout> | undefined

  function take(next: SignIn) {
    current.value = next
    clearTimeout(timer)
    if (!OVER.includes(next.state)) timer = setTimeout(() => void poll(next.id), POLL_MS)
    else if (next.state === 'done') {
      api.changed()
      onDone(next)
    }
  }

  async function poll(id: string) {
    // A failed look is not a failed sign-in: the next one tells.
    const next = await api.signIn(id).catch(() => null)
    if (current.value?.id !== id) return
    if (next) take(next)
    else timer = setTimeout(() => void poll(id), POLL_MS)
  }

  async function start(body: SignInCreate) {
    busy.value = true
    const answer = await attempt(api.startSignIn(body), t('signIn.failed'))
    busy.value = false
    if (answer) take(answer.value)
  }

  async function paste(text: string) {
    const id = current.value?.id
    if (!id) return
    busy.value = true
    const answer = await attempt(api.pasteSignIn(id, text), t('signIn.failed'))
    busy.value = false
    if (answer && current.value?.id === id) take(answer.value)
  }

  /** Forget it; one that still runs is ended on the computer too, or the next one would wait for it. */
  function stop(leaving = false) {
    clearTimeout(timer)
    const { value } = current
    current.value = null
    if (value && !OVER.includes(value.state)) void api.cancelSignIn(value.id, leaving).catch(() => undefined)
  }

  const leave = () => stop(true)
  globalThis.addEventListener('pagehide', leave)
  onScopeDispose(() => {
    globalThis.removeEventListener('pagehide', leave)
    stop()
  })
  return { current, busy, running: computed(() => !!current.value && !OVER.includes(current.value.state)), start, paste, stop: () => stop() }
}
