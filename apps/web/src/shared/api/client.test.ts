import { describe, expect, it } from 'vitest'

import { ApiError, csrfMiddleware, readCookie, toApiError } from './client'

function run(method: string) {
  const request = new Request('http://localhost/api/auth/logout', { method })
  const onRequest = csrfMiddleware.onRequest!
  return onRequest({ request } as Parameters<typeof onRequest>[0]) as Request
}

describe('readCookie', () => {
  it('finds a cookie among others and decodes it', () => {
    expect(readCookie('tp_csrf', 'a=1; tp_csrf=abc%3D%3D; b=2')).toBe('abc==')
    expect(readCookie('missing', 'a=1')).toBeUndefined()
  })
})

describe('csrfMiddleware', () => {
  it('adds the token header to state-changing requests only', () => {
    document.cookie = 'tp_csrf=token-123'
    expect(run('POST').headers.get('X-CSRF-Token')).toBe('token-123')
    expect(run('DELETE').headers.get('X-CSRF-Token')).toBe('token-123')
    expect(run('GET').headers.get('X-CSRF-Token')).toBeNull()
  })
})

describe('toApiError', () => {
  it('maps the server error envelope', () => {
    const error = toApiError(409, { error: { code: 'conflict', message: '已被修改', details: { a: 1 } } })
    expect(error).toBeInstanceOf(ApiError)
    expect([error.status, error.code, error.message]).toEqual([409, 'conflict', '已被修改'])
  })

  it('falls back when the body is not an error envelope', () => {
    expect(toApiError(502, 'Bad Gateway').code).toBe('http_error')
  })
})
