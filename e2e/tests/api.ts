import { type APIRequestContext, expect } from '@playwright/test'

/** The API of ThingPrism as the web page uses it: signed in with cookies, writing with the CSRF header. */
export class Api {
  constructor(private readonly request: APIRequestContext) {}

  async get<T>(path: string): Promise<T> {
    return this.call<T>('GET', path)
  }

  async post<T>(path: string, body?: unknown): Promise<T> {
    return this.call<T>('POST', path, body)
  }

  async call<T>(method: string, path: string, body?: unknown): Promise<T> {
    const response = await this.send(method, path, body)
    expect(response.ok(), `${method} ${path}: ${response.status()} ${await response.text()}`).toBe(true)
    return (response.status() === 204 ? undefined : await response.json()) as T
  }

  /** The status and, of a refusal, its code. */
  async refusal(method: string, path: string, body?: unknown): Promise<{ status: number; code?: string }> {
    const response = await this.send(method, path, body)
    const answer = (await response.json().catch(() => ({}))) as { error?: { code: string } }
    return { status: response.status(), code: answer.error?.code }
  }

  private async send(method: string, path: string, body?: unknown) {
    const csrf = (await this.request.storageState()).cookies.find((c) => c.name === 'tp_csrf')?.value
    return this.request.fetch(`/api${path}`, { method, data: body, headers: csrf ? { 'x-csrf-token': csrf } : {} })
  }
}
