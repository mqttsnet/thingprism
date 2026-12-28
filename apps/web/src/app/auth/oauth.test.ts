import { describe, expect, it } from 'vitest'

import '@/app/i18n'

import { oauthErrorMessage, withoutOAuthParams } from './oauth'

describe('oauth helpers', () => {
  it('explains the callback error codes and falls back for unknown ones', () => {
    expect(oauthErrorMessage('no_account')).toContain('绑定')
    expect(oauthErrorMessage('cancelled')).toBe('已取消授权。')
    expect(oauthErrorMessage('something-new')).toBe('第三方登录失败，请重试。')
  })

  it('drops only the oauth_* parameters from the query', () => {
    expect(withoutOAuthParams({ redirect: '/w/1', oauth_error: 'expired', oauth_linked: 'github', tab: ['a', 'b'] })).toEqual({
      redirect: '/w/1',
      tab: ['a', 'b'],
    })
  })
})
