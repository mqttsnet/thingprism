import { type IncomingMessage, type ServerResponse } from 'node:http'

import { json, readBody, sleep } from './http'

/** What a key may do at the stand-in service, and what it answers. */
export interface KeyPlan {
  models: string[]
  /** Refuse with this instead of answering, as a service does when a limit is reached. */
  refuse?: { status: number; message: string; code?: string; retryAfter?: number }
  /** What it says. */
  text?: string
}

export interface Asked {
  method: string
  path: string
  key: string
  model: string | null
  stream: boolean
  body: Record<string, unknown> | null
  /** The user name at the stand-in proxy the request came through; null: it came directly. */
  via: string | null
}

/**
 * An AI service with an OpenAI-compatible interface: a list of models and chat completions, whole or
 * as a stream. It understands no other protocol. Given a tool it uses it once, and then says its text.
 * Every answer reports the same tokens: 1,200 in, 1,000 of them from the cache, 80 out.
 */
export class AiService {
  readonly asked: Asked[] = []
  private readonly plans = new Map<string, KeyPlan>()

  /** Makes a key known (again). Unknown keys get 401, as anywhere. */
  key(name: string, plan: KeyPlan): string {
    this.plans.set(name, plan)
    return name
  }

  /** The key is not accepted any more, as after it was revoked on the vendor's website. */
  revoke(name: string) {
    this.plans.delete(name)
  }

  /** The questions asked with `key`, without looking at its models. */
  chats(key: string): Asked[] {
    return this.asked.filter((a) => a.key === key && a.method === 'POST')
  }

  async handle(req: IncomingMessage, res: ServerResponse, url: URL, via: string | null): Promise<boolean> {
    if (!url.pathname.startsWith('/v1/')) return false
    const key = (req.headers.authorization ?? '').replace(/^Bearer /, '')
    const body = req.method === 'POST' ? (JSON.parse(await readBody(req)) as Record<string, unknown>) : null
    const model = typeof body?.model === 'string' ? body.model : null
    this.asked.push({ method: req.method ?? '', path: url.pathname, key, model, stream: body?.stream === true, body, via })

    const plan = this.plans.get(key)
    if (!plan) {
      json(res, 401, { error: { message: 'Incorrect API key provided', type: 'invalid_request_error', code: 'invalid_api_key' } })
    } else if (req.method === 'GET' && url.pathname === '/v1/models') {
      json(res, 200, { object: 'list', data: plan.models.map((id) => ({ id, object: 'model', owned_by: 'stand-in' })) })
    } else if (req.method === 'POST' && url.pathname === '/v1/chat/completions') {
      await this.chat(res, plan, model ?? '', body ?? {})
    } else {
      json(res, 404, { error: { message: 'Not found' } })
    }
    return true
  }

  private async chat(res: ServerResponse, plan: KeyPlan, model: string, body: Record<string, unknown>) {
    if (plan.refuse) {
      const { status, message, code, retryAfter } = plan.refuse
      if (retryAfter) res.setHeader('retry-after', String(retryAfter))
      json(res, status, { error: { message, type: code ?? 'error', code: code ?? null } })
      return
    }
    const text = plan.text ?? '好'
    const id = `chatcmpl-${this.asked.length}`
    const usage = { prompt_tokens: 1200, completion_tokens: 80, total_tokens: 1280, prompt_tokens_details: { cached_tokens: 1000 } }
    const call = toolCall(body, id)
    if (body.stream !== true) {
      const message = call ? { role: 'assistant', content: null, tool_calls: [call] } : { role: 'assistant', content: text }
      json(res, 200, { id, object: 'chat.completion', model, choices: [{ index: 0, message, finish_reason: call ? 'tool_calls' : 'stop' }], usage })
      return
    }
    res.writeHead(200, { 'content-type': 'text/event-stream', 'cache-control': 'no-cache' })
    const send = (part: object) => res.write(`data: ${JSON.stringify({ id, object: 'chat.completion.chunk', model, ...part })}\n\n`)
    if (call) send({ choices: [{ index: 0, delta: { tool_calls: [{ index: 0, ...call }] }, finish_reason: null }] })
    for (const [piece] of (call ? '' : text).matchAll(/[\s\S]{1,4}/gu)) {
      send({ choices: [{ index: 0, delta: { content: piece }, finish_reason: null }] })
      await sleep(5)
    }
    send({ choices: [{ index: 0, delta: {}, finish_reason: call ? 'tool_calls' : 'stop' }] })
    send({ choices: [], usage })
    res.end('data: [DONE]\n\n')
  }
}

/** The first tool it was given, with a word; null when there is none, or its result has come back. */
function toolCall(body: Record<string, unknown>, id: string) {
  const [tool] = (body.tools ?? []) as { function: { name: string } }[]
  const last = (body.messages as { role: string }[] | undefined)?.at(-1)
  if (!tool || last?.role === 'tool') return null
  return { id: `call-${id}`, type: 'function', function: { name: tool.function.name, arguments: '{"word":"ok"}' } }
}
