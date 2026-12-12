import { createHash, randomUUID } from 'node:crypto'
import { createServer, type IncomingMessage, type Server, type ServerResponse } from 'node:http'
import { createServer as createTcpServer, type Server as TcpServer, type Socket } from 'node:net'

/**
 * A controllable model service (OpenAI and Anthropic protocols, with a model list), a SearXNG-style
 * search service, a scripted GitHub and a mail server, served from the Playwright container. ThingPrism reaches them over the compose network through the container's
 * network alias (e2e/run.sh starts it with `--network-alias e2e-runner`). Plain HTTP is accepted
 * there because the host name has no dot, like any other service on the local network.
 *
 * Every model reply is scripted by the test, so the acceptance tests do not depend on a real model.
 * Requests with `stream: true` get server-sent events; others (AI tasks, which call tools) get the
 * whole answer as JSON, with the scripted tool calls.
 */
export const MOCK_HOST = process.env.E2E_MOCK_HOST ?? 'e2e-runner'
export const MOCK_PORT = Number(process.env.E2E_MOCK_PORT ?? 18080)
export const MODEL_URL = `http://${MOCK_HOST}:${MOCK_PORT}/v1`
export const SEARCH_URL = `http://${MOCK_HOST}:${MOCK_PORT}`
/** Synthetic key; the mock refuses every other key with 401. */
export const MODEL_KEY = 'sk-e2e-synthetic-0001'
/**
 * A scripted GitHub, set up as GitHub Enterprise Server: e2e/run.sh starts ThingPrism with
 * THINGPRISM_GITHUB_URL pointing here and this client ID and secret.
 */
export const GITHUB_CLIENT_ID = 'e2e-github-client'
export const GITHUB_CLIENT_SECRET = 'e2e-github-secret-0001'

/**
 * A mail server for verification codes: e2e/run.sh starts ThingPrism with THINGPRISM_SMTP_HOST,
 * THINGPRISM_SMTP_PORT and THINGPRISM_SMTP_SECURITY=none pointing here.
 */
export const SMTP_PORT = Number(process.env.E2E_SMTP_PORT ?? 2525)

export interface GitHubAccount {
  id: number
  login: string
  name: string
  /** The first one is primary. */
  emails: { email: string; verified: boolean }[]
}

interface Grant {
  account: GitHubAccount
  challenge: string
  redirectUri: string
}

export interface ScriptedReply {
  text: string
  /** Stream everything but the last piece, then wait for release(). */
  hold?: boolean
  /** Tools the model calls (non-streaming requests only). */
  calls?: { name: string; arguments: Record<string, unknown> }[]
}

/** Models the mock lists at GET /v1/models. */
export const MOCK_MODELS = ['mock-writer', 'mock-writer-mini', 'mock-claude']

export interface ChatRequest {
  key: string
  protocol: 'openai' | 'anthropic'
  model: string
  maxTokens?: number
  /** Content blocks and tool results are flattened to JSON text. */
  messages: { role: string; content: string }[]
  /** Names of the tools offered to the model. */
  tools: string[]
  stream: boolean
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
  /** Who is signed in to the scripted GitHub; its consent page approves sign-ins as this account. */
  githubAccount: GitHubAccount | null = null
  /** Token exchanges ThingPrism made, and whether client secret, code, callback and PKCE all matched. */
  readonly tokenExchanges: boolean[] = []
  private grants = new Map<string, Grant>()
  private githubTokens = new Map<string, GitHubAccount>()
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
    if (req.method === 'GET' && url.pathname === '/login/oauth/authorize') return this.authorize(url, res)
    if (req.method === 'POST' && url.pathname === '/login/oauth/access_token') return this.githubToken(req, res)
    if (req.method === 'GET' && url.pathname.startsWith('/api/v3/')) return this.githubApi(req, url, res)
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

  /** GitHub's consent page: "Authorize" returns a code, "Cancel" returns access_denied. */
  private authorize(url: URL, res: ServerResponse) {
    const q = url.searchParams
    const account = this.githubAccount
    if (q.get('client_id') !== GITHUB_CLIENT_ID || q.get('code_challenge_method') !== 'S256' || !account) {
      res.writeHead(400, { 'content-type': 'text/plain' }).end('bad authorize request')
      return
    }
    const redirectUri = q.get('redirect_uri') ?? ''
    const back = (params: Record<string, string>) => {
      const target = new URL(redirectUri)
      for (const [key, value] of Object.entries({ ...params, state: q.get('state') ?? '' })) target.searchParams.set(key, value)
      return escapeHtml(target.toString())
    }
    const code = randomUUID()
    this.grants.set(code, { account, challenge: q.get('code_challenge') ?? '', redirectUri })
    res.writeHead(200, { 'content-type': 'text/html; charset=utf-8' })
    res.end(
      `<!doctype html><title>Mock GitHub</title><h1>Authorize ThingPrism</h1>` +
        `<p>Signed in as ${escapeHtml(account.login)}</p>` +
        `<a href="${back({ code })}">Authorize</a> <a href="${back({ error: 'access_denied' })}">Cancel</a>`,
    )
  }

  private async githubToken(req: IncomingMessage, res: ServerResponse) {
    const form = new URLSearchParams(await readBody(req))
    const grant = this.grants.get(form.get('code') ?? '')
    this.grants.delete(form.get('code') ?? '')
    const verifier = form.get('code_verifier') ?? ''
    const ok =
      !!grant &&
      form.get('client_id') === GITHUB_CLIENT_ID &&
      form.get('client_secret') === GITHUB_CLIENT_SECRET &&
      form.get('redirect_uri') === grant.redirectUri &&
      createHash('sha256').update(verifier).digest('base64url') === grant.challenge
    this.tokenExchanges.push(ok)
    res.writeHead(200, { 'content-type': 'application/json' })
    if (!ok) {
      res.end(JSON.stringify({ error: 'bad_verification_code' }))
      return
    }
    const token = `gho_${randomUUID()}`
    this.githubTokens.set(token, grant.account)
    res.end(JSON.stringify({ access_token: token, token_type: 'bearer', scope: 'read:user,user:email' }))
  }

  private githubApi(req: IncomingMessage, url: URL, res: ServerResponse) {
    const account = this.githubTokens.get((req.headers.authorization ?? '').replace(/^Bearer /, ''))
    if (!account) {
      res.writeHead(401, { 'content-type': 'application/json' }).end(JSON.stringify({ message: 'Bad credentials' }))
      return
    }
    let body: unknown
    if (url.pathname === '/api/v3/user') body = { id: account.id, login: account.login, name: account.name }
    else if (url.pathname === '/api/v3/user/emails') {
      body = account.emails.map((e, i) => ({ email: e.email, verified: e.verified, primary: i === 0, visibility: null }))
    } else {
      res.writeHead(404, { 'content-type': 'application/json' }).end(JSON.stringify({ message: 'Not Found' }))
      return
    }
    res.writeHead(200, { 'content-type': 'application/json' }).end(JSON.stringify(body))
  }

  private async chat(req: IncomingMessage, res: ServerResponse, protocol: ChatRequest['protocol']) {
    const body = JSON.parse(await readBody(req)) as {
      model: string
      max_tokens?: number
      stream?: boolean
      system?: string
      messages: { role: string; content: unknown }[]
      tools?: ({ name: string } | { function: { name: string } })[]
    }
    const key = keyOf(req)
    const turns = body.messages.map((m) => ({
      role: m.role,
      content: typeof m.content === 'string' ? m.content : JSON.stringify(m.content ?? m),
    }))
    const messages = body.system ? [{ role: 'system', content: body.system }, ...turns] : turns
    const tools = (body.tools ?? []).map((t) => ('function' in t ? t.function.name : t.name))
    const stream = body.stream === true
    const request: ChatRequest = { key, protocol, model: body.model, maxTokens: body.max_tokens, messages, tools, stream }
    this.chats.push(request)
    if (key !== MODEL_KEY) return this.refuse(res)
    const check = body.max_tokens !== undefined && body.max_tokens <= 16
    const scripted: ScriptedReply = check ? { text: '好' } : (this.replies.shift() ?? { text: '（没有安排回复）' })
    if (!stream) {
      res.writeHead(200, { 'content-type': 'application/json' })
      res.end(JSON.stringify(whole(protocol, scripted, this.chats.length)))
      return
    }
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

/** A whole answer, with the scripted tool calls, in the protocol's own shape. Every answer reports the
 * same tokens, counted each protocol's way: 1,200 in (1,000 of them from the cache) and 80 out. */
function whole(protocol: ChatRequest['protocol'], reply: ScriptedReply, n: number) {
  const calls = reply.calls ?? []
  if (protocol === 'anthropic') {
    return {
      type: 'message',
      role: 'assistant',
      content: [
        ...(reply.text ? [{ type: 'text', text: reply.text }] : []),
        ...calls.map((c, i) => ({ type: 'tool_use', id: `toolu_${n}_${i}`, name: c.name, input: c.arguments })),
      ],
      stop_reason: calls.length ? 'tool_use' : 'end_turn',
      usage: { input_tokens: 200, cache_read_input_tokens: 1000, output_tokens: 80 },
    }
  }
  const message: Record<string, unknown> = { role: 'assistant', content: reply.text || null }
  if (calls.length) {
    message.tool_calls = calls.map((c, i) => ({
      id: `call_${n}_${i}`,
      type: 'function',
      function: { name: c.name, arguments: JSON.stringify(c.arguments) },
    }))
  }
  return {
    choices: [{ index: 0, message, finish_reason: calls.length ? 'tool_calls' : 'stop' }],
    usage: { prompt_tokens: 1200, completion_tokens: 80, prompt_tokens_details: { cached_tokens: 1000 } },
  }
}

function openaiEvent(content: string): string {
  return `data: ${JSON.stringify({ choices: [{ index: 0, delta: { content } }] })}\n\n`
}

function anthropicEvent(text: string): string {
  const data = { type: 'content_block_delta', index: 0, delta: { type: 'text_delta', text } }
  return `event: content_block_delta\ndata: ${JSON.stringify(data)}\n\n`
}

export interface Mail {
  from: string
  to: string[]
  /** Headers and body as sent, after SMTP dot-unstuffing. */
  data: string
}

/** A plain SMTP server (no TLS, no login) that keeps every message it accepts. */
export class MockMail {
  readonly messages: Mail[] = []
  private server: TcpServer | null = null
  private sockets = new Set<Socket>()

  async start(): Promise<this> {
    this.server = createTcpServer((socket) => this.session(socket))
    await new Promise<void>((resolve, reject) => {
      this.server!.once('error', reject)
      this.server!.listen(SMTP_PORT, '0.0.0.0', resolve)
    })
    return this
  }

  async stop() {
    for (const socket of this.sockets) socket.destroy()
    await new Promise<void>((resolve) => (this.server ? this.server.close(() => resolve()) : resolve()))
  }

  /** Messages sent to `address`, oldest first. */
  to(address: string): Mail[] {
    return this.messages.filter((m) => m.to.includes(address.toLowerCase()))
  }

  /** The six-digit code in the latest message to `address`. */
  codeFor(address: string): string | undefined {
    const mail = this.to(address).at(-1)
    return mail ? /\b(\d{6})\b/.exec(body(mail))?.[1] : undefined
  }

  private session(socket: Socket) {
    this.sockets.add(socket)
    socket.on('close', () => this.sockets.delete(socket))
    socket.on('error', () => socket.destroy())
    socket.setEncoding('latin1')
    const say = (line: string) => socket.write(`${line}\r\n`)
    let buffer = ''
    let mail: Mail | null = null
    let data: string[] | null = null
    say('220 e2e-runner ESMTP mock')
    socket.on('data', (chunk: string) => {
      buffer += chunk
      let end: number
      while ((end = buffer.indexOf('\r\n')) >= 0) {
        const line = buffer.slice(0, end)
        buffer = buffer.slice(end + 2)
        if (data) {
          if (line === '.') {
            this.messages.push({ ...mail!, data: data.join('\r\n') })
            mail = null
            data = null
            say('250 queued')
          } else data.push(line.startsWith('..') ? line.slice(1) : line)
          continue
        }
        const [verb = '', ...rest] = line.split(' ')
        const arg = rest.join(' ')
        const address = () => (/<([^>]*)>/.exec(arg)?.[1] ?? '').toLowerCase()
        switch (verb.toUpperCase()) {
          case 'EHLO':
            say('250-e2e-runner')
            say('250 8BITMIME')
            break
          case 'HELO':
          case 'NOOP':
            say('250 ok')
            break
          case 'RSET':
            mail = null
            say('250 ok')
            break
          case 'MAIL':
            mail = { from: address(), to: [], data: '' }
            say('250 ok')
            break
          case 'RCPT':
            if (!mail) say('503 need MAIL first')
            else {
              mail.to.push(address())
              say('250 ok')
            }
            break
          case 'DATA':
            if (!mail?.to.length) say('503 need RCPT first')
            else {
              data = []
              say('354 end with <CRLF>.<CRLF>')
            }
            break
          case 'QUIT':
            say('221 bye')
            socket.end()
            break
          default:
            say('502 not implemented')
        }
      }
    })
  }
}

/** The text body of a single-part message, quoted-printable decoded. */
export function body(mail: Mail): string {
  const raw = mail.data.slice(mail.data.indexOf('\r\n\r\n') + 4)
  const bytes = raw.replace(/=\r\n/g, '').replace(/=([0-9A-F]{2})/g, (_, hex: string) => String.fromCharCode(parseInt(hex, 16)))
  return Buffer.from(bytes, 'latin1').toString('utf8')
}

function escapeHtml(text: string): string {
  return text.replace(/[&<>"']/g, (c) => `&#${c.charCodeAt(0)};`)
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
