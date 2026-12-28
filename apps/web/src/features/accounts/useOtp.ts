import { usePreferences } from '@/app/preferences'
import { attempt } from '@/shared/api/attempt'
import { t } from '@/shared/i18n/text'
import { copyText } from '@/shared/lib/clipboard'
import { confirmIdentity, identityCheck } from '@/shared/native/desktop'
import { toastDone, toastError } from '@/shared/ui/toast'

import { useAccountApi, type Account } from './api'

/** For a minute after the owner was confirmed, codes are shown without asking again. */
const TRUST_MS = 60_000
let trustedUntil = 0

/**
 * One-time codes are kept from somebody who only finds the screen open: where the desktop app can, it
 * asks for the fingerprint or the system password first.
 */
export function useOtp() {
  const api = useAccountApi()
  const preferences = usePreferences()

  async function confirmed(): Promise<boolean> {
    if (!preferences.confirmIdentity || Date.now() < trustedUntil) return true
    const check = await identityCheck().catch(() => null)
    if (!check?.available) return true
    if (!(await confirmIdentity(t('accounts.otp.reason')).catch(() => false))) return false
    trustedUntil = Date.now() + TRUST_MS
    return true
  }

  async function read(account: Account) {
    if (!(await confirmed())) return null
    return (await attempt(api.otpCode(account.id), t('common.failed')))?.value ?? null
  }

  async function copy(account: Account): Promise<void> {
    const current = await read(account)
    if (!current) return
    if (await copyText(current.code)) toastDone(t('accounts.otp.copied', { count: current.seconds_left }))
    else toastError(t('ui.copyBlocked'))
  }

  return { read, copy }
}
