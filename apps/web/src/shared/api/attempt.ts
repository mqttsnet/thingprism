import { t } from '../i18n/text'
import { ApiError, errorText } from './client'
import { toastError } from '../ui/toast'

/** Opens the log of a failed action; set once by the shell, so this folder needs no router. */
let openTrace: ((traceId: string) => void) | undefined

export function onOpenTrace(open: ((traceId: string) => void) | undefined): void {
  openTrace = open
}

/** The way to the log of an action, or undefined where there is no log to open. */
export function traceLog(traceId: string | null | undefined): (() => void) | undefined {
  const open = openTrace
  return traceId && open ? () => open(traceId) : undefined
}

/** Say what went wrong, with the way to its log when the server kept one. */
export function reportError(error: unknown, fallback: string): void {
  const run = traceLog(error instanceof ApiError ? error.traceId : undefined)
  toastError(errorText(error, fallback), run && { label: t('common.viewLog'), run })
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
