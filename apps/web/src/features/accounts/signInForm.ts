import type { Account, LoginMethod, SignInCreate } from './api'
import type { Provider, Use, VendorInfo } from './vendors'

/** What somebody fills in to sign in: for a new account, or for one more login of an existing one. */
export interface SignInForm {
  uses: Record<'work' | 'chat', boolean>
  name: string
  /** `1`…`8` or `h0`…`h359`; empty takes the one that is suggested. */
  color: string
  method: LoginMethod | ''
  poolId: string
  proxyId: string
  deviceId: string
  apiKey: string
  baseUrl: string
}

/** Whether at least one way to work with a tool is known to do what it should. */
const works = (provider: Provider) => provider.open_modes.some((mode) => !provider.unproven?.[mode])

/** What a vendor's new account is for until somebody chooses: work, unless only its chat is sure. */
export function firstUses(vendor: Pick<VendorInfo, 'work' | 'chat'>): SignInForm['uses'] {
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

export const emptyForm = (vendor?: Pick<VendorInfo, 'work' | 'chat'>): SignInForm => ({
  uses: vendor ? firstUses(vendor) : { work: false, chat: false },
  name: '',
  color: '',
  method: '',
  poolId: '',
  proxyId: '',
  deviceId: '',
  apiKey: '',
  baseUrl: '',
})

/** The way to sign in that is chosen, or the vendor's first one. */
export function methodOf(form: SignInForm, provider: Provider): LoginMethod {
  return form.method && provider.login_methods.includes(form.method) ? form.method : provider.login_methods[0]!
}

/** What is still missing before it can start; null when nothing is. */
export function missing(form: SignInForm, provider: Provider): 'key' | 'address' | null {
  if (methodOf(form, provider) === 'api_key' && !form.apiKey.trim()) return 'key'
  return provider.needs_base_url && !form.baseUrl.trim() ? 'address' : null
}

/** The request for one sign-in. `account` is there for another login of an account that exists. */
export function signInBody(form: SignInForm, provider: Provider, account?: Pick<Account, 'id'> | null, seatId?: string): SignInCreate {
  const method = methodOf(form, provider)
  return {
    provider: provider.id,
    method,
    device_id: provider.kind === 'api' ? null : form.deviceId || null,
    api_key: method === 'api_key' ? form.apiKey.trim() : null,
    base_url: form.baseUrl.trim() || null,
    seat_id: seatId ?? null,
    ...(account
      ? // The name is the account's already; the server ignores this one.
        { account_id: account.id, name: '' }
      : {
          name: form.name.trim(),
          color: form.color || null,
          proxy_id: form.proxyId || null,
          // Pools are for work and the gateway; a login on a website has none.
          pool_id: provider.use === 'chat' ? null : form.poolId || null,
        }),
  }
}
