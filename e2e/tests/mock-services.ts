import { createServer, type IncomingMessage, type Server, type ServerResponse } from 'node:http'

/**
 * A controllable model service (OpenAI and Anthropic protocols, with a model list) and a
 * SearXNG-style search service, served from the
 * Playwright container. ThingPrism reaches them over the compose network through the container's
 * network alias (e2e/run.sh starts it with `--network-alias e2e-runner`). Plain HTTP is accepted
 * there because the host name has no dot, like any other service on the local network.
 *
 * Every model reply is scripted by the test, so the acceptance tests do not depend on a real model.
 */
export const MOCK_HOST = process.env.E2E_MOCK_HOST ?? 'e2e-runner'
export const MOCK_PORT = Number(process.env.E2E_MOCK_PORT ?? 18080)
export const MODEL_URL = `http://${MOCK_HOST}:${MOCK_PORT}/v1`
export const SEARCH_URL = `http://${MOCK_HOST}:${MOCK_PORT}`
/** Synthetic key; the mock refuses every other key with 401. */
export const MODEL_KEY = 'sk-e2e-synthetic-0001'

export interface ScriptedReply {
  text: string
  /** Stream everything but the last piece, then wait for release(). */
  hold?: boolean
}

/** Models the mock lists at GET /v1/models. */
export const MOCK_MODELS = ['mock-writer', 'mock-writer-mini', 'mock-claude']

export interface ChatRequest {
  key: string
  protocol: 'openai' | 'anthropic'
  model: string
  maxTokens?: number
  messages: { role: string; content: string }[]
}

export interface SearchHit {
  title: string
  url: string
  content: string
}

export class MockServices {
  /** Every request as "METHOD /path", to prove that refused links were never fetched. */
  readonly requests: string[] = []
  readonly chats: ChatRequest[] = []
  readonly searches: string[] = []
  searchStatus = 200
  searchResults: SearchHit[] = []
  private replies: ScriptedReply[] = []
  private releases: (() => void)[] = []
  private server: Server | null = null

  /** Queue the next model replies, in order. Connection checks do not use the queue. */
  reply(...replies: (string | ScriptedReply)[]) {
    this.replies.push(...replies.map((r) => (typeof r === 'string' ? { text: r } : r)))
  }

  /** Let held replies finish. */
  release() {
    for (const release of this.releases.splice(0)) release()
  }

  /** Generations, without connection checks (those ask for at most a few tokens). */
  generations(): ChatRequest[] {
    return this.chats.filter((c) => c.maxTokens === undefined || c.maxTokens > 16)
  }

  /** The latest chat request that was a real generation (not a connection check). */
  lastPrompt(): string {
    const chat = this.generations().at(-1)
    return chat?.messages.map((m) => m.content).join('\n') ?? ''
  }

  async start(): Promise<this> {
    this.server = createServer((req, res) => {
      this.handle(req, res).catch(() => res.destroy())
    })
    await new Promise<void>((resolve, reject) => {
      this.server!.once('error', reject)
      this.server!.listen(MOCK_PORT, '0.0.0.0', resolve)
    })
    return this
  }

  async stop() {
    this.release()
    await new Promise<void>((resolve) => (this.server ? this.server.close(() => resolve()) : resolve()))
    this.server?.closeAllConnections()
  }

  private async handle(req: IncomingMessage, res: ServerResponse) {
    const url = new URL(req.url ?? '/', 'http://mock')
    this.requests.push(`${req.method} ${url.pathname}`)
    if (req.method === 'POST' && url.pathname === '/v1/chat/completions') return this.chat(req, res, 'openai')
    if (req.method === 'POST' && url.pathname === '/v1/messages') return this.chat(req, res, 'anthropic')
    if (req.method === 'GET' && url.pathname === '/v1/models') return this.models(req, res)
    if (req.method === 'GET' && url.pathname === '/search') return this.search(url, res)
    res.writeHead(404, { 'content-type': 'text/plain' }).end('not found')
  }

  private refuse(res: ServerResponse) {
    res.writeHead(401, { 'content-type': 'application/json' })
    res.end(JSON.stringify({ error: { message: 'Incorrect API key provided' } }))
  }

  private models(req: IncomingMessage, res: ServerResponse) {
    if (keyOf(req) !== MODEL_KEY) return this.refuse(res)
    res.writeHead(200, { 'content-type': 'application/json' })
    res.end(JSON.stringify({ object: 'list', data: MOCK_MODELS.map((id) => ({ id, object: 'model' })) }))
  }

  private async chat(req: IncomingMessage, res: ServerResponse, protocol: ChatRequest['protocol']) {
    const body = JSON.parse(await readBody(req)) as {
      model: string
      max_tokens?: number
      system?: string
      messages: ChatRequest['messages']
    }
    const key = keyOf(req)
    const messages = body.system ? [{ role: 'system', content: body.system }, ...body.messages] : body.messages
    const request: ChatRequest = { key, protocol, model: body.model, maxTokens: body.max_tokens, messages }
    this.chats.push(request)
    if (key !== MODEL_KEY) return this.refuse(res)
    const check = body.max_tokens !== undefined && body.max_tokens <= 16
    const scripted = check ? { text: '好' } : (this.replies.shift() ?? { text: '（没有安排回复）' })
    const event = protocol === 'anthropic' ? anthropicEvent : openaiEvent
    res.writeHead(200, { 'content-type': 'text/event-stream', 'cache-control': 'no-cache' })
    const pieces = Array.from(scripted.text.matchAll(/[\s\S]{1,4}/gu), (m) => m[0])
    const last = pieces.pop() ?? ''
    for (const piece of pieces) {
      res.write(event(piece))
      await sleep(20)
    }
    if (scripted.hold) await new Promise<void>((resolve) => this.releases.push(resolve))
    res.write(event(last))
    res.write(protocol === 'anthropic' ? 'event: message_stop\ndata: {"type":"message_stop"}\n\n' : 'data: [DONE]\n\n')
    res.end()
  }

  private search(url: URL, res: ServerResponse) {
    this.searches.push(url.searchParams.get('q') ?? '')
    if (this.searchStatus !== 200) {
      res.writeHead(this.searchStatus, { 'content-type': 'text/plain' }).end('upstream error')
      return
    }
    res.writeHead(200, { 'content-type': 'application/json' })
    res.end(JSON.stringify({ query: url.searchParams.get('q'), results: this.searchResults }))
  }
}

function keyOf(req: IncomingMessage): string {
  return String(req.headers['x-api-key'] ?? '') || (req.headers.authorization ?? '').replace(/^Bearer /, '')
}

function openaiEvent(content: string): string {
  return `data: ${JSON.stringify({ choices: [{ index: 0, delta: { content } }] })}\n\n`
}

function anthropicEvent(text: string): string {
  const data = { type: 'content_block_delta', index: 0, delta: { type: 'text_delta', text } }
  return `event: content_block_delta\ndata: ${JSON.stringify(data)}\n\n`
}

function readBody(req: IncomingMessage): Promise<string> {
  return new Promise((resolve, reject) => {
    const chunks: Buffer[] = []
    req.on('data', (chunk: Buffer) => chunks.push(chunk))
    req.on('end', () => resolve(Buffer.concat(chunks).toString('utf8')))
    req.on('error', reject)
  })
}

const sleep = (ms: number) => new Promise((resolve) => setTimeout(resolve, ms))
