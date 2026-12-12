import { IconBrandGithub, IconBrandGoogle } from '@tabler/icons-vue'
import { useQuery } from '@tanstack/vue-query'
import { computed, toValue, type Component, type MaybeRefOrGetter } from 'vue'
import type { LocationQuery, LocationQueryRaw } from 'vue-router'

import { api, unwrap, type Schemas } from '@/shared/api/client'

export type OAuthProvider = Schemas['OAuthProvider']
export type ProviderInfo = Schemas['OAuthProviderOut']
export type Identity = Schemas['IdentityOut']

export const PROVIDER_ICONS: Record<OAuthProvider, Component> = { google: IconBrandGoogle, github: IconBrandGithub }
export const PROVIDER_NAMES: Record<OAuthProvider, string> = { google: 'Google', github: 'GitHub' }

/** What the server's callback means by `?oauth_error=<code>`. */
const ERRORS: Record<string, string> = {
  cancelled: '已取消授权。',
  expired: '授权已过期或不是从这个浏览器发起的，请重新操作。',
  not_configured: '管理员没有开启这种登录方式。',
  provider_failed: '授权没有完成，请重试。',
  unavailable: '暂时连不上登录服务，请稍后重试。',
  no_account: '没有找到与这个账号对应的用户。请先用邮箱和密码登录，在「设置 → 登录方式」中绑定后再使用，或联系管理员。',
  no_verified_email: '这个账号没有已验证的邮箱，无法确认是谁。请先用邮箱和密码登录，在「设置 → 登录方式」中绑定。',
  account_disabled: '账号已停用，请联系管理员。',
  account_pending: '账号正在等待管理员审核，通过后就可以登录。',
  identity_taken: '这个账号已经绑定了其他用户。',
  other_account_linked: '已经绑定了另一个同类账号，请先解除绑定。',
}

export function oauthErrorMessage(code: string): string {
  return ERRORS[code] ?? '第三方登录失败，请重试。'
}

/** The query without the callback's `oauth_*` parameters, once they have been shown. */
export function withoutOAuthParams(query: LocationQuery): LocationQueryRaw {
  return Object.fromEntries(Object.entries(query).filter(([key]) => !key.startsWith('oauth_')))
}

/**
 * Whether a visitor may sign up (with the code of the sign-up link they opened, if any), whether an
 * emailed code and an admin's approval are needed, and which address domains are allowed. Read
 * again whenever a page needs it: an admin may change it at any time.
 */
export function useRegistration(invite: MaybeRefOrGetter<string | undefined> = undefined) {
  return useQuery({
    queryKey: computed(() => ['registration', toValue(invite) ?? '']),
    queryFn: () => unwrap(api.GET('/api/register', { params: { query: { invite: toValue(invite) || undefined } } })),
  })
}

/** Sign-in providers this deployment offers; an empty list when none is configured. */
export function useAuthProviders() {
  return useQuery({
    queryKey: ['auth-providers'],
    queryFn: () => unwrap(api.GET('/api/auth/providers')),
    staleTime: Infinity,
  })
}

/**
 * Leave for the provider's consent page. It comes back to `redirect` (a path on this site) signed
 * in or, with `link`, with the account bound to the signed-in user.
 */
export async function startOAuth(provider: OAuthProvider, options: { redirect?: string; link?: boolean } = {}) {
  const { url } = await unwrap(
    api.POST('/api/auth/oauth/{provider}/start', {
      params: { path: { provider } },
      body: { redirect: options.redirect ?? null, link: options.link ?? false },
    }),
  )
  globalThis.location.assign(url)
}
