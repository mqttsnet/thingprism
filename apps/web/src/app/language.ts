import { defineStore } from 'pinia'
import { ref, watch } from 'vue'

import { api, unwrap } from '@/shared/api/client'
import { applyLanguage, readLanguage, type Language } from '@/shared/i18n/text'

import { useSession } from './auth/session'

/**
 * The interface language: what the user chose on any device, or before signing in what was chosen in
 * this browser. The server needs it too, for e-mails and notifications.
 */
export const useLanguage = defineStore('language', () => {
  const session = useSession()
  const language = ref<Language>(readLanguage())

  function show(next: Language) {
    language.value = next
    applyLanguage(next)
  }

  watch(
    () => session.user?.language,
    (chosen) => chosen && chosen !== language.value && show(chosen),
    { immediate: true },
  )

  /** Shown at once; answers whether the server knows too. */
  async function choose(next: Language): Promise<void> {
    show(next)
    if (session.user) session.user = await unwrap(api.PATCH('/api/auth/me', { body: { language: next } }))
  }

  return { language, choose }
})
