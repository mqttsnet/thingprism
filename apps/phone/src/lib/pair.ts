import type { LocationQuery } from 'vue-router'

import { api, unwrap } from '@/shared/api/client'

/** The pairing code of /m/pair?code=…, or null. */
export function pairingCode(query: LocationQuery): string | null {
  const code = query.code
  return typeof code === 'string' && code.trim() ? code.trim() : null
}

/** Exchange the code for a login session on this phone (the server sets the cookie). */
export async function pair(code: string): Promise<void> {
  await unwrap(api.POST('/api/auth/pair', { body: { code } }))
}
