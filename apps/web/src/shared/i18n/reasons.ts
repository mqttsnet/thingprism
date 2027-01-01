import { countryName } from '../icons/flags'
import { comesBackText, momentText, stampText } from '../lib/time'
import { REASONS_EN } from './reasons.en'
import { locale, t } from './text'

/** A server's `Reason`; an API error is one too, and so is an event of the log. */
export interface ReasonLike {
  code: string
  text: string
  params?: Record<string, unknown> | null
}

/** Values that are a word of ours themselves, or end with one: `@this_server` for a computer nobody has named, `Codex · @this_server` for a tool on it. */
const WORDS: Record<string, string> = { '@this_server': 'devices.thisServer' }
export function labelText(value: string): string {
  const at = value.lastIndexOf('@')
  const key = at === 0 || value.slice(0, Math.max(at, 0)).endsWith(' · ') ? WORDS[value.slice(at)] : undefined
  if (key) return value.slice(0, at) + t(key)
  // A role in the middle of a sentence. Its Chinese word is in the server's sentence already.
  return /^@role_/.test(value) ? (REASONS_EN[value.slice(1)] ?? value) : value
}

/** A moment is sent in UTC; it is said in the reader's zone. */
const MOMENT = /^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}/
function shown(value: unknown): string {
  const text = labelText(String(value))
  return MOMENT.test(text) ? stampText(text, new Date()) : text
}

/** The words with their values, all at once: a name may have braces in it. Undefined when one is missing. */
function fill(words: string, values: ReadonlyMap<string, string>): string | undefined {
  let complete = true
  const filled = words.replace(/\{(\w+)\}/g, (hole, name: string) => values.get(name) ?? ((complete = false), hole))
  return complete ? filled : undefined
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
  const filled = words && fill(words, new Map(params.map(([name, value]) => [name, shown(value)])))
  if (filled) return filled
  return params.reduce((text, [, value]) => (MOMENT.test(String(value)) ? text.replaceAll(String(value), shown(value)) : text), reason.text)
}

/**
 * The line of a notification. A moment something comes back is counted down (「2 小时 14 分后恢复」), or, with
 * `stays`, said as a time: a system notification stands there for hours and cannot count. Countries are sent
 * by their codes.
 */
export function lineText(line: ReasonLike, now: Date, { stays = false } = {}): string {
  const said = Object.entries(line.params ?? {}).map(([name, value]): [string, string, string] => {
    const raw = String(value)
    if (name === 'at' && MOMENT.test(raw)) return [name, raw, stays ? momentText(raw, now) : comesBackText(raw, now)]
    if (name.endsWith('_country')) return [name, raw, countryName(raw)]
    return [name, raw, shown(value)]
  })
  const words = locale.value === 'zh-CN' ? undefined : REASONS_EN[line.code]
  const filled = words && fill(words, new Map(said.map(([name, , value]) => [name, value])))
  if (filled) return filled
  // The server's sentence has the raw values in it.
  return said.reduce((text, [name, raw, value]) => (name === 'at' || name.endsWith('_country') || MOMENT.test(raw) ? putIn(text, raw, value) : text), line.text)
}

const HAN = /\p{Script=Han}/u
/** Chinese has a space between its characters and digits or Latin letters: 「最早 16:20 恢复」. */
function putIn(text: string, raw: string, value: string): string {
  const at = text.indexOf(raw)
  if (at < 0) return text
  const [before, after] = [text.slice(0, at), text.slice(at + raw.length)]
  const apart = (a: string | undefined, b: string | undefined) => (a && b && HAN.test(a) !== HAN.test(b) && /[\p{L}\d]/u.test(a) && /[\p{L}\d]/u.test(b) ? ' ' : '')
  return `${before}${apart(before.at(-1), value[0])}${value}${apart(value.at(-1), after[0])}${after}`
}
