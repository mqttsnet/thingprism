import { hasText, t, type TextParams } from './text'

/** A server's `Reason`; an API error is one too. */
export interface ReasonLike {
  code: string
  text: string
  params?: Record<string, unknown> | null
}

/** Where the words for a code are: log steps are called `instance.start/proxy`, which is no key. */
export const reasonKey = (code: string) => `reasons.${code.replace(/[./-]/g, '_')}`

/**
 * Why something is as it is, in the reader's language: the server sends a code with its values, the
 * words are in ./reasons.messages.ts. A code this version does not know falls back to the server's
 * own text.
 */
export function reasonText(reason: ReasonLike | null | undefined): string {
  if (!reason) return ''
  const key = reasonKey(reason.code)
  return hasText(key) ? t(key, (reason.params ?? {}) as TextParams) : reason.text
}
