import createClient, { type Middleware } from 'openapi-fetch'

import type { components, paths } from './generated/schema'
import { serverMiddleware } from './server'

export type Schemas = components['schemas']

export const CSRF_COOKIE = 'tp_csrf'
export const CSRF_HEADER = 'X-CSRF-Token'
const UNSAFE_METHODS = new Set(['POST', 'PUT', 'PATCH', 'DELETE'])

/** Error shape returned by every API endpoint: `{ error: { code, message, details } }`. */
export class ApiError extends Error {
  constructor(
    readonly status: number,
    readonly code: string,
    message: string,
    readonly details?: unknown,
  ) {
    super(message)
    this.name = 'ApiError'
  }
}

export function readCookie(name: string, source = globalThis.document?.cookie ?? ''): string | undefined {
  for (const part of source.split(';')) {
    const [key, ...value] = part.trim().split('=')
    if (key === name) return decodeURIComponent(value.join('='))
  }
  return undefined
}

/** Double-submit CSRF: echo the readable cookie in a header on state-changing requests. */
export const csrfMiddleware: Middleware = {
  onRequest({ request }) {
    if (UNSAFE_METHODS.has(request.method)) {
      const token = readCookie(CSRF_COOKIE)
      if (token) request.headers.set(CSRF_HEADER, token)
    }
    return request
  },
}

/** The server's message for a failed request, or `fallback` for anything else (network, bugs). */
export function errorText(error: unknown, fallback: string): string {
  return error instanceof ApiError ? error.message : fallback
}

export function toApiError(status: number, body: unknown): ApiError {
  const error = (body as { error?: { code?: string; message?: string; details?: unknown } } | undefined)?.error
  return new ApiError(status, error?.code ?? 'http_error', error?.message ?? `请求失败（${status}）`, error?.details)
}

export const api = createClient<paths>({ baseUrl: '/', credentials: 'same-origin' })
api.use(csrfMiddleware, serverMiddleware)

/** Unwrap an openapi-fetch result: return data or throw ApiError. */
export async function unwrap<T>(
  request: Promise<{ data?: T; error?: unknown; response: Response }>,
): Promise<T> {
  const { data, error, response } = await request
  if (!response.ok) throw toApiError(response.status, error)
  return data as T
}
