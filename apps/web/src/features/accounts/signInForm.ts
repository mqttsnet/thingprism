import type { Schemas } from '@/shared/api/client'

import type { Account, LoginMethod, SignInCreate } from './api'
import type { Provider, Use, VendorInfo } from './vendors'

export type UnsavedKeyIn = Schemas['UnsavedKeyIn']

export const BROWSERS = ['default', 'chrome', 'safari', 'edge', 'firefox', 'brave', 'arc', 'chromium'] as const
export type SignInBrowser = (typeof BROWSERS)[number]
export type SignInPlace = 'builtin' | 'system_browser'

/** 在哪里登录: the three cards people choose from first. */
export type Where = 'builtin' | 'system_browser' | 'link'
export const WHERE_ICONS: Record<Where, string> = { builtin: 'window', system_browser: 'globe', link: 'copy' }
export const METHOD_ICONS: Record<LoginMethod, string> = {
  browser: 'globe',
  link: 'copy',
  device_code: 'cards',
  api_key: 'key',
  existing: 'laptop',
  app: 'open',
  window: 'window',
}

/** What somebody fills in to sign in: for a new account, or for one more login of an existing one. */
export interface SignInForm {
  uses: Record<'work' | 'chat', boolean>
  name: string
  /** `1`…`8` or `h0`…`h359`; empty takes the one that is suggested. */
  color: string
  method: LoginMethod | ''
  /** For the method `browser`: a window of the account's own, or the computer's browser. */
  place: 'builtin' | 'system_browser'
  browser: (typeof BROWSERS)[number]
  poolId: string
  /** Empty: a direct connection. Null: not settled yet, which is what the workspace's default is for. */
  proxyId: string | null
  deviceId: string
  apiKey: string
  baseUrl: string
  options: Record<string, string>
  /** Typed by hand, for a service that shows no list. */
  models: string[]
}

export interface EnumOptionField {
  key: string
  title: string
  values: string[]
  defaultValue: string
}

/** Extract enum choices declared in a provider's JSON Schema options_model, without naming any vendor. */
export function enumOptionsOf(provider: Pick<Provider, 'options_schema'>): EnumOptionField[] {
  const properties = (provider.options_schema as { properties?: Record<string, Record<string, unknown>> } | null)?.properties
  if (!properties || typeof properties !== 'object') return []
  const fields: EnumOptionField[] = []
  for (const [key, spec] of Object.entries(properties)) {
    if (!spec || typeof spec !== 'object') continue
    const rawEnum = Array.isArray(spec.enum) ? spec.enum.filter((v): v is string => typeof v === 'string') : []
    if (!rawEnum.length) continue
    const defaultValue = typeof spec.default === 'string' && rawEnum.includes(spec.default) ? spec.default : rawEnum[0]!
    fields.push({
      key,
      title: typeof spec.title === 'string' ? spec.title : key,
      values: rawEnum,
      defaultValue,
    })
  }
  return fields
}

/** Fill in each declared option with the user's pick or the schema's default. */
export function resolvedOptions(form: Pick<SignInForm, 'options'>, provider: Pick<Provider, 'options_schema'>): Record<string, string> {
  const out: Record<string, string> = {}
  for (const field of enumOptionsOf(provider)) {
    const picked = form.options[field.key]
    out[field.key] = picked && field.values.includes(picked) ? picked : field.defaultValue
  }
  return out
}

/** Whether at least one way to work with a tool is known to do what it should. */
const works = (provider: Provider) => provider.open_modes.some((mode) => !provider.unproven?.[mode])

/**
 * What a vendor's new account is for until somebody chooses: what it was wanted for on the page they come
 * from, else work, unless only its chat is sure.
 */
export function firstUses(vendor: Pick<VendorInfo, 'work' | 'chat'>, wanted?: Use): SignInForm['uses'] {
  if (wanted === 'chat' && vendor.chat) return { work: false, chat: true }
  if (wanted === 'work' && vendor.work) return { work: true, chat: false }
  const work = !!vendor.work && (works(vendor.work) || !vendor.chat)
  return { work, chat: !work && !!vendor.chat }
}

/** One use on or off; null when that would leave none. */
export function toggleUse(uses: SignInForm['uses'], use: 'work' | 'chat'): SignInForm['uses'] | null {
  const next = { ...uses, [use]: !uses[use] }
  return next.work || next.chat ? next : null
}

/** Each use has a sign-in of its own; they run one after the other, work first. */
export const signInOrder = (uses: SignInForm['uses']): Use[] => (['work', 'chat'] as const).filter((use) => uses[use])

export const emptyForm = (
  vendor?: Pick<VendorInfo, 'work' | 'chat'>,
  wanted?: Use,
  defaults?: { place?: SignInPlace; browser?: SignInBrowser },
): SignInForm => ({
  uses: vendor ? firstUses(vendor, wanted) : { work: false, chat: false },
  name: '',
  color: '',
  method: '',
  place: defaults?.place ?? 'builtin',
  browser: defaults?.browser ?? 'default',
  poolId: '',
  proxyId: null,
  deviceId: '',
  apiKey: '',
  baseUrl: '',
  options: {},
  models: [],
})

/** Format remaining sign-in validity as MM:SS; empty when expired or unparseable. */
export function remainingClock(expiresAt: string | null | undefined, now: Date): string {
  if (!expiresAt) return ''
  const ms = Date.parse(expiresAt) - now.getTime()
  if (!Number.isFinite(ms) || ms <= 0) return ''
  const total = Math.floor(ms / 1000)
  const mins = Math.floor(total / 60)
  const secs = total % 60
  return `${String(mins).padStart(2, '0')}:${String(secs).padStart(2, '0')}`
}

/** Clean up a pasted OAuth callback URL or code (trims quotes/brackets or extracts URL from surrounding log text). */
export function normalizeCallbackPaste(raw: string): string {
  const cleaned = raw.trim().replace(/^["'`<]+|["'`>]+$/g, '').trim()
  if (!cleaned) return ''
  const match = cleaned.match(/https?:\/\/[^\s"'<>]+/i)
  return match ? match[0] : cleaned
}

/** The way to sign in that is chosen, or the vendor's first one. */
export function methodOf(form: SignInForm, provider: Provider): LoginMethod {
  if (form.method && provider.login_methods.includes(form.method)) return form.method
  return provider.login_methods.includes('browser') ? 'browser' : provider.login_methods[0]!
}

/** The card that is chosen; null when it is one of the other ways. */
export function whereOf(form: SignInForm, provider: Provider): Where | null {
  const method = methodOf(form, provider)
  return method === 'browser' ? form.place : method === 'link' ? 'link' : null
}

/**
 * The ways that have no card. A seat is a person's sign-in, never a key; and the sign-in that is on a
 * computer already is taken only from one's own.
 */
export function otherMethods(provider: Provider, { seat = false, own = true } = {}): LoginMethod[] {
  const cards: LoginMethod[] = provider.login_methods.includes('browser') ? ['browser', 'link'] : []
  return provider.login_methods.filter((m) => !cards.includes(m) && !(seat && m === 'api_key') && !(!own && m === 'existing'))
}

/**
 * The address the account gets: none when it is the service's own, so that it stays right when that changes.
 * Whoever has no address of its own always needs one.
 */
export function addressOf(typed: string, provider: Pick<Provider, 'needs_base_url' | 'default_base_url'>): string | null {
  const plain = (url: string | null | undefined) => (url ?? '').trim().replace(/\/+$/, '')
  const url = plain(typed)
  return url && (provider.needs_base_url || url !== plain(provider.default_base_url)) ? url : null
}

/** Not settled yet: nothing is said of it, and the server takes the workspace's default. Null would be a direct connection. */
const wayOut = ({ proxyId }: SignInForm) => (proxyId === null ? {} : { proxy_id: proxyId || null })

/** What is asked of a key before it is added (`UnsavedKeyIn`): just what adding it would send. */
export const unsavedKey = (form: SignInForm, provider: Provider): UnsavedKeyIn => ({
  provider: provider.id,
  api_key: form.apiKey.trim(),
  base_url: addressOf(form.baseUrl, provider),
  options: resolvedOptions(form, provider),
  ...wayOut(form),
})

/** What is still missing before it can start; null when nothing is. A service of one's own may want no key. */
export function missing(form: SignInForm, provider: Provider): 'key' | 'address' | null {
  if (provider.needs_base_url) return form.baseUrl.trim() ? null : 'address'
  return methodOf(form, provider) === 'api_key' && !form.apiKey.trim() ? 'key' : null
}

/** The request for one sign-in. `account` is there for another login of an account that exists. */
export function signInBody(form: SignInForm, provider: Provider, account?: Pick<Account, 'id'> | null, seatId?: string): SignInCreate {
  const method = methodOf(form, provider)
  return {
    provider: provider.id,
    method,
    place: method === 'browser' ? form.place : null,
    browser: method === 'browser' && form.place === 'system_browser' ? form.browser : null,
    device_id: provider.kind === 'api' ? null : form.deviceId || null,
    api_key: method === 'api_key' ? form.apiKey.trim() : null,
    base_url: addressOf(form.baseUrl, provider),
    options: resolvedOptions(form, provider),
    models: form.models,
    seat_id: seatId ?? null,
    ...(account
      ? // The name is the account's already; the server ignores this one.
        { account_id: account.id, name: '' }
      : {
          name: form.name.trim(),
          color: form.color || null,
          ...wayOut(form),
          // Pools are for work and the gateway; a login on a website has none.
          pool_id: provider.use === 'chat' ? null : form.poolId || null,
        }),
  }
}
