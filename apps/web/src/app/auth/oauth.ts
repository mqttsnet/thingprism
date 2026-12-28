import { useQuery } from '@tanstack/vue-query'
import { computed, toValue, type MaybeRefOrGetter } from 'vue'
import type { LocationQuery, LocationQueryRaw } from 'vue-router'

import { api, unwrap, type Schemas } from '@/shared/api/client'
import { hasText, t } from '@/shared/i18n/text'

export type OAuthProvider = Schemas['OAuthProvider']
export type ProviderInfo = Schemas['OAuthProviderOut']
export type Identity = Schemas['IdentityOut']

export const PROVIDER_NAMES: Record<OAuthProvider, string> = { google: 'Google', github: 'GitHub' }

/** What the server's callback means by `?oauth_error=<code>`. */
export function oauthErrorMessage(code: string): string {
  return t(hasText(`oauth.${code}`) ? `oauth.${code}` : 'oauth.other')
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
