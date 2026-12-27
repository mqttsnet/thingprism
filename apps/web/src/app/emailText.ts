import { maskEmail } from '@/shared/lib/email'

import { usePreferences } from './preferences'

/** How an e-mail address is shown anywhere: hidden in part, unless 设置 → 隐私 says otherwise. */
export function useEmailText() {
  const preferences = usePreferences()
  return (email: string | null | undefined) => (email && preferences.hideEmails ? maskEmail(email) : (email ?? ''))
}
