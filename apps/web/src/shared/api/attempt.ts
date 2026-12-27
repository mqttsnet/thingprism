import { t } from '../i18n/text'
import { ApiError, errorText } from './client'
import { toastError } from '../ui/toast'

/** Opens the log of a failed action; set once by the shell, so this folder needs no router. */
let openTrace: ((traceId: string) => void) | undefined

export function onOpenTrace(open: (traceId: string) => void): void {
  openTrace = open
}

/** Say what went wrong, with the way to its log when the server kept one. */
export function reportError(error: unknown, fallback: string): void {
  const traceId = error instanceof ApiError ? error.traceId : undefined
  const open = openTrace
  toastError(errorText(error, fallback), traceId && open ? { label: t('common.viewLog'), run: () => open(traceId) } : undefined)
}

/**
 * Do something the user asked for. When it fails the page says so and this answers undefined, so
 * callers only write what happens when it works.
 */
export async function attempt<T>(work: Promise<T>, fallback: string): Promise<{ value: T } | undefined> {
  try {
    return { value: await work }
  } catch (error) {
    reportError(error, fallback)
    return undefined
  }
}
