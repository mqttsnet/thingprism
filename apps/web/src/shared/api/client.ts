import createClient, { type Middleware } from 'openapi-fetch'

import { reasonText } from '../i18n/reasons'
import { t } from '../i18n/text'
import type { components, paths } from './generated/schema'
import { positionMiddleware } from './livePosition'
import { serverMiddleware } from './server'

export type Schemas = components['schemas']

export const CSRF_COOKIE = 'tp_csrf'
export const CSRF_HEADER = 'X-CSRF-Token'
const UNSAFE_METHODS = new Set(['POST', 'PUT', 'PATCH', 'DELETE'])

interface ErrorBody {
  code?: string
  message?: string
  details?: unknown
  trace_id?: string | null
  params?: Record<string, unknown> | null
}

/** Error shape returned by every API endpoint: `{ error: { code, message, details, params, trace_id } }`. */
export class ApiError extends Error {
  constructor(
    readonly status: number,
    readonly code: string,
    message: string,
    readonly details?: unknown,
    /** The log of what was tried, when the server kept one. */
    readonly traceId?: string,
    /** Values for the words of `code` in the interface language. */
    readonly params?: Record<string, unknown>,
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

/** Why a request failed, in the reader's language, or `fallback` for anything else (network, bugs). */
export function errorText(error: unknown, fallback: string): string {
  return error instanceof ApiError ? reasonText({ code: error.code, text: error.message, params: error.params }) : fallback
}

export function toApiError(status: number, body: unknown): ApiError {
  const error = (body as { error?: ErrorBody } | undefined)?.error
  const message = error?.message ?? t('common.requestFailed', { status })
  return new ApiError(status, error?.code ?? 'http_error', message, error?.details, error?.trace_id ?? undefined, error?.params ?? undefined)
}

export const api = createClient<paths>({ baseUrl: '/', credentials: 'same-origin' })
api.use(csrfMiddleware, serverMiddleware, positionMiddleware)

/** Unwrap an openapi-fetch result: return data or throw ApiError. */
export async function unwrap<T>(
  request: Promise<{ data?: T; error?: unknown; response: Response }>,
): Promise<T> {
  const { data, error, response } = await request
  if (!response.ok) throw toApiError(response.status, error)
  return data as T
}
