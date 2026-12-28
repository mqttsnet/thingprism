import { t } from '@/shared/i18n/text'

export const LEAST_PASSWORD = 10

/** What is wrong with a new password that was entered twice; '' while nothing is, or not yet. */
export function newPasswordProblem(next: string, repeat: string): string {
  if (next && next.length < LEAST_PASSWORD) return t('account.password.tooShort', { count: LEAST_PASSWORD })
  return repeat && repeat !== next ? t('account.password.different') : ''
}
