import { stampText } from '../lib/time'
import { REASONS_EN } from './reasons.en'
import { locale, t } from './text'

/** A server's `Reason`; an API error is one too, and so is an event of the log. */
export interface ReasonLike {
  code: string
  text: string
  params?: Record<string, unknown> | null
}

/** Values that are a word of ours themselves: `@this_server` for a computer nobody has named. */
const WORDS: Record<string, string> = { '@this_server': 'devices.thisServer' }
export function labelText(value: string): string {
  const key = WORDS[value]
  return key ? t(key) : value
}

/** A moment is sent in UTC; it is said in the reader's zone. */
const MOMENT = /^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}/
function shown(value: unknown): string {
  const text = labelText(String(value))
  return MOMENT.test(text) ? stampText(text, new Date()) : text
}

/**
 * Why something is as it is, in the reader's language. The server's own text is a complete Chinese
 * sentence; other languages have their words here, by code. A code this version does not know, or a
 * value that did not come, falls back to the server's text.
 */
export function reasonText(reason: ReasonLike | null | undefined): string {
  if (!reason) return ''
  const params = Object.entries(reason.params ?? {})
  const words = locale.value === 'zh-CN' ? undefined : REASONS_EN[reason.code]
  if (words) {
    const filled = params.reduce((text, [name, value]) => text.replaceAll(`{${name}}`, shown(value)), words)
    if (!/\{\w+\}/.test(filled)) return filled
  }
  return params.reduce((text, [, value]) => (MOMENT.test(String(value)) ? text.replaceAll(String(value), shown(value)) : text), reason.text)
}
