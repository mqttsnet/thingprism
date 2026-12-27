import { defineStore } from 'pinia'
import { computed, ref } from 'vue'

import { stored as storedChoice } from '@/app/preferences'
import { attempt } from '@/shared/api/attempt'
import { t } from '@/shared/i18n/text'

import { useWebViewApi, useWebViews, type WebView } from './api'
import { embedded } from './embedded'

/** Which account was looked at last, and how the list stands; kept on this computer. */
export const useChatChoice = defineStore('chat-choice', () => {
  const chosen = storedChoice<string>('chat-chosen', '')
  const folded = storedChoice<string>('chat-folded', '')
  const narrow = storedChoice<boolean>('chat-narrow', false)
  const foldedVendors = computed(() => folded.value.split(' ').filter(Boolean))

  function fold(vendorId: string) {
    const now = foldedVendors.value
    folded.value = (now.includes(vendorId) ? now.filter((v) => v !== vendorId) : [...now, vendorId]).join(' ')
  }
  return { chosen, narrow, foldedVendors, fold }
})

/** Opening, bringing back and closing the page of a login; what goes wrong is said once, with its log. */
export function useChatPages() {
  const views = useWebViews()
  const pages = useWebViewApi()
  const busy = ref(false)

  async function run<T>(work: () => Promise<T>, fallback: string): Promise<{ value: T } | undefined> {
    if (busy.value) return undefined
    busy.value = true
    try {
      return await attempt(work(), t(fallback))
    } finally {
      busy.value = false
    }
  }

  return {
    views,
    busy,
    viewOf: (accountId: string): WebView | undefined => views.byAccount.value.get(accountId),
    open: (accountId: string) => run(async () => pages.open(accountId, (await embedded.support()).native), 'chat.notOpened'),
    /** In a browser window although the app could show it: where that did not work. */
    openOutside: (accountId: string) => run(() => pages.open(accountId, false), 'chat.notOpened'),
    /** Inside the desktop app: at once in the page, and remembered for the next time. */
    zoom: (view: WebView, percent: number) =>
      run(async () => {
        await embedded.zoom(view.id, percent)
        return pages.zoom(view.id, percent)
      }, 'chat.notZoomed'),
    close: (view: WebView) => run(() => pages.close(view.id), 'chat.notClosed'),
    confirmSignIn: (view: WebView) => run(() => pages.confirmSignIn(view.id), 'chat.notConfirmed'),
  }
}
