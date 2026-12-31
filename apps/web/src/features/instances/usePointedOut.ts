import { nextTick, ref, watch, type Ref } from 'vue'

import { t } from '@/shared/i18n/text'
import { useQueryParam } from '@/shared/lib/useQueryParam'
import { toastInfo } from '@/shared/ui/toast'

interface Listed {
  id: string
}

/**
 * `?id=…` leads to one window of the list: it is marked and brought into view, also when the page was open
 * already. The address is cleared at once, so that the same notification leads here a second time. A list
 * that does not have it is asked for again before it is said to be gone.
 */
export function usePointedOut(
  windows: { data: Readonly<Ref<unknown>>; refetch: () => Promise<unknown> },
  list: Readonly<Ref<readonly Listed[]>>,
  show: () => void,
) {
  const asked = useQueryParam('id')
  const pointed = ref<string | null>(null)
  /** The address changes a moment later, and the list may do so before: this one is looked after already. */
  let going: string | null = null
  const there = (id: string) => list.value.some((window) => window.id === id)

  async function point(id: string) {
    asked.value = null
    if (!there(id)) await windows.refetch()
    if (!there(id)) {
      toastInfo(t('windows.gone'))
      return
    }
    show()
    pointed.value = id
    await nextTick()
    const rows = [...document.querySelectorAll<HTMLElement>('[data-window]')]
    rows.find((row) => row.dataset.window === id)?.scrollIntoView({ block: 'center' })
  }

  watch(
    [asked, windows.data],
    ([id, loaded]) => {
      if (!id) going = null
      if (!id || !loaded || id === going) return
      going = id
      void point(id)
    },
    { immediate: true },
  )
  return { pointed, letGo: () => (pointed.value = null) }
}
