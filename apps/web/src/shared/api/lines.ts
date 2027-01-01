import { toApiError } from './client'

/**
 * An answer that comes line by line (`application/x-ndjson`), each line as soon as it is known. Throws an
 * `ApiError` when the server refuses, as `unwrap` does.
 */
export async function* linesOf<T>(request: Promise<{ data?: unknown; error?: unknown; response: Response }>): AsyncGenerator<T> {
  const { data, error, response } = await request
  if (!response.ok) throw toApiError(response.status, error)
  const reader = (data as ReadableStream<Uint8Array>).getReader()
  const text = new TextDecoder()
  let rest = ''
  try {
    for (;;) {
      const { value, done } = await reader.read()
      const lines = (rest + text.decode(value, { stream: !done })).split('\n')
      rest = done ? '' : lines.pop()!
      for (const line of lines) if (line.trim()) yield JSON.parse(line) as T
      if (done) return
    }
  } finally {
    void reader.cancel().catch(() => undefined)
  }
}
