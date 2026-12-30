import { defineStore } from 'pinia'
import { computed, ref } from 'vue'

import { stored as storedChoice } from '@/app/preferences'
import { attempt } from '@/shared/api/attempt'
import { api, unwrap, type Schemas } from '@/shared/api/client'
import { inWorkspace, useWorkspaceId } from '@/shared/api/workspace'
import { t } from '@/shared/i18n/text'

import { useWebViewApi, useWebViews, type WebView } from './api'
import { embedded } from './embedded'

/** Which account was looked at last, and how the list stands; kept on this computer. */
export const useChatChoice = defineStore('chat-choice', () => {
  const chosen = storedChoice<string>('chat-chosen', '')
  const folded = storedChoice<string>('chat-folded', '')
  const narrow = storedChoice<boolean>('chat-narrow', false)
  /** Account IDs that had live tabs open during the last session, for one-click restore after restart. */
  const savedTabsRaw = storedChoice<string>('chat-open-tabs', '')
  const foldedVendors = computed(() => folded.value.split(' ').filter(Boolean))
  const savedTabs = computed(() => savedTabsRaw.value.split(' ').filter(Boolean))

  function fold(vendorId: string) {
    const now = foldedVendors.value
    folded.value = (now.includes(vendorId) ? now.filter((v) => v !== vendorId) : [...now, vendorId]).join(' ')
  }
  function rememberTabs(ids: readonly string[]) {
    savedTabsRaw.value = [...new Set(ids)].slice(0, 32).join(' ')
  }
  return { chosen, narrow, foldedVendors, savedTabs, fold, rememberTabs }
})

/**
 * Opening, switching and closing chat pages. Operations are tracked per account/view rather than behind a
 * single global lock so rapid clicks between tabs never get dropped.
 */
const TOUCH_COOLDOWN_MS = 60_000
const lastTouched = new Map<string, number>()

export function useChatPages() {
  const workspaceId = useWorkspaceId()
  const views = useWebViews()
  const pages = useWebViewApi()
  const pending = ref<ReadonlySet<string>>(new Set())

  const busy = computed(() => pending.value.size > 0)
  const isBusy = (key: string) => pending.value.has(key)

  async function run<T>(key: string, work: () => Promise<T>, fallback: string): Promise<{ value: T } | undefined> {
    if (pending.value.has(key)) return undefined
    pending.value = new Set([...pending.value, key])
    try {
      return await attempt(work(), t(fallback))
    } finally {
      pending.value = new Set([...pending.value].filter((k) => k !== key))
    }
  }

  async function open(accountId: string) {
    const existing = views.byAccount.value.get(accountId)
    const native = (await embedded.support()).native
    // Switching back to an already-open embedded tab: zero cache churn and zero HTTP roundtrip on rapid
    // flips; quietly touch server-side LRU at most once a minute so active tabs stay pinned.
    if (native && existing?.engine === 'embedded' && (existing.state === 'open' || existing.state === 'opening')) {
      const now = Date.now()
      if (now - (lastTouched.get(accountId) ?? 0) > TOUCH_COOLDOWN_MS) {
        lastTouched.set(accountId, now)
        void pages.touch(accountId).catch(() => undefined)
      }
      return { value: existing }
    }
    return run(`open:${accountId}`, () => pages.open(accountId, native), 'chat.notOpened')
  }

  /** Switch an account's environment engine to `embedded` and open it directly inside the app tab strip. */
  function preferEmbedded(accountId: string) {
    return run(
      `open:${accountId}`,
      async () => {
        await unwrap(
          api.PATCH('/api/workspaces/{workspace_id}/accounts/{account_id}/environment', {
            params: inWorkspace(workspaceId.value, { account_id: accountId }),
            body: { engine: 'embedded' } as Schemas['EnvironmentUpdate'],
          }),
        )
        return pages.open(accountId, true)
      },
      'chat.notOpened',
    )
  }

  return {
    views,
    busy,
    isBusy,
    viewOf: (accountId: string): WebView | undefined => views.byAccount.value.get(accountId),
    open,
    preferEmbedded,
    /** In a browser window although the app could show it: where that did not work. */
    openOutside: (accountId: string) => run(`open:${accountId}`, () => pages.open(accountId, false), 'chat.notOpened'),
    /** Inside the desktop app: at once in the page, and remembered for the next time. */
    zoom: (view: WebView, percent: number) =>
      run(
        `zoom:${view.id}`,
        async () => {
          await embedded.zoom(view.id, percent)
          return pages.zoom(view.id, percent)
        },
        'chat.notZoomed',
      ),
    close: (view: WebView) => run(`close:${view.id}`, () => pages.close(view.id), 'chat.notClosed'),
    confirmSignIn: (view: WebView) => run(`confirm:${view.id}`, () => pages.confirmSignIn(view.id), 'chat.notConfirmed'),
  }
}
