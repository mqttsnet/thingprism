import { createHash, randomUUID } from 'node:crypto'
import { type IncomingMessage, type ServerResponse } from 'node:http'

import { readBody } from './http'

export const GITHUB_CLIENT_ID = 'e2e-github-client'
export const GITHUB_CLIENT_SECRET = 'e2e-github-secret-0001'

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

/**
 * GitHub's sign-in, set up as GitHub Enterprise Server: e2e/run.sh starts ThingPrism with
 * THINGPRISM_GITHUB_URL pointing here and this client ID and secret.
 */
export class GitHub {
  /** Who is signed in there; its consent page approves sign-ins as this account. */
  account: GitHubAccount | null = null
  /** Token exchanges ThingPrism made, and whether client secret, code, callback and PKCE all matched. */
  readonly tokenExchanges: boolean[] = []
  private readonly grants = new Map<string, Grant>()
  private readonly tokens = new Map<string, GitHubAccount>()

  async handle(req: IncomingMessage, res: ServerResponse, url: URL): Promise<boolean> {
    if (req.method === 'GET' && url.pathname === '/login/oauth/authorize') this.authorize(url, res)
    else if (req.method === 'POST' && url.pathname === '/login/oauth/access_token') await this.githubToken(req, res)
    else if (req.method === 'GET' && url.pathname.startsWith('/api/v3/')) this.githubApi(req, url, res)
    else return false
    return true
  }

  /** GitHub's consent page: "Authorize" returns a code, "Cancel" returns access_denied. */
  private authorize(url: URL, res: ServerResponse) {
    const q = url.searchParams
    const account = this.account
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
      `<!doctype html><title>GitHub</title><h1>Authorize ThingPrism</h1>` +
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
    this.tokens.set(token, grant.account)
    res.end(JSON.stringify({ access_token: token, token_type: 'bearer', scope: 'read:user,user:email' }))
  }

  private githubApi(req: IncomingMessage, url: URL, res: ServerResponse) {
    const account = this.tokens.get((req.headers.authorization ?? '').replace(/^Bearer /, ''))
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
}

function escapeHtml(text: string): string {
  return text.replace(/[&<>"']/g, (c) => `&#${c.charCodeAt(0)};`)
}
