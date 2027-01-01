/**
 * An API key that a web page offers: `thingprism://add?name=…&url=…&format=…&model=…#key=…` (docs/add-link.md). Anybody can
 * write such a link, so everything that is not exactly this is refused. Where the key would go decides the server
 * (`POST /accounts/offer`), and the person, who sees it.
 */
export interface KeyOffer {
  name: string
  address: string
  format: OfferFormat
  models: string[]
  key: string
}

const FORMATS = ['auto', 'chat', 'messages', 'responses', 'generate'] as const
type OfferFormat = (typeof FORMATS)[number]

/** Each has a text of its own (`accounts.offer.problem`). */
export type OfferProblem = 'broken' | 'extra' | 'address' | 'key'

const START = 'thingprism://add'
const LONGEST = { link: 4000, name: 80, address: 300, model: 120, models: 20, key: 500 }
const ONCE = ['name', 'url', 'format']
/** Spaces are fine in a name; what cannot be seen, or turns the direction of writing, is not. */
// eslint-disable-next-line no-control-regex
const UNSEEN = /[\u0000-\u001f\u007f-\u009f\u200b-\u200f\u2028-\u202e\u2060-\u2069\ufeff]/
const KEY = /^[\x21-\x7e]+$/

export function readOffer(link: string): KeyOffer | { problem: OfferProblem } {
  const no = (problem: OfferProblem) => ({ problem })
  if (link.length > LONGEST.link || !link.startsWith(`${START}?`)) return no('broken')
  const [query = '', fragment = '', ...rest] = link.slice(START.length + 1).split('#')
  if (rest.length) return no('broken')
  const params = new URLSearchParams(query)
  const names = [...params.keys()]
  if (names.some((n) => n !== 'model' && !ONCE.includes(n)) || ONCE.some((n) => params.getAll(n).length > 1)) return no('extra')
  const secret = new URLSearchParams(fragment)
  if ([...secret.keys()].join() !== 'key') return no([...secret.keys()].length ? 'extra' : 'key')

  const key = secret.get('key')!
  if (!KEY.test(key) || key.length > LONGEST.key) return no('key')
  const address = params.get('url') ?? ''
  if (!isWebAddress(address)) return no('address')
  const name = (params.get('name') ?? '').trim()
  const models = params.getAll('model').map((m) => m.trim())
  const format = (params.get('format') ?? 'auto') as OfferFormat
  const texts = [name, ...models]
  const fits = name.length <= LONGEST.name && models.length <= LONGEST.models && models.every((m) => m && m.length <= LONGEST.model)
  if (!fits || !FORMATS.includes(format) || texts.some((text) => UNSEEN.test(text))) return no('broken')
  return { name, address, format, models, key }
}

/** A host with a name on the internet, by HTTPS, and nothing hidden in the address. */
function isWebAddress(text: string): boolean {
  if (text.length > LONGEST.address || !URL.canParse(text)) return false
  const url = new URL(text)
  const named = /^(?=.*[a-z])[a-z0-9-]+(\.[a-z0-9-]+)+$/.test(url.hostname) && !/^[\d.]+$/.test(url.hostname)
  const inside = /(^|\.)(local|localhost|internal|lan|test|home\.arpa)$/.test(url.hostname)
  return url.protocol === 'https:' && !url.username && !url.password && !url.search && !url.hash && named && !inside
}
