import { createServer, type Server } from 'node:http'

import { AiService } from './ai-service'
import { GitHub } from './github'
import { json } from './http'
import { MailServer } from './mail'
import { ProxyProvider } from './proxy'

/** The name ThingPrism reaches the test container under (e2e/run.sh gives it this alias). */
export const HOST = process.env.E2E_STAND_IN_HOST ?? 'e2e-runner'
const PORT = 18080
export const PROXY_PORT = 18081
const SMTP_PORT = 2525

/** The address of the stand-in AI service. Plain HTTP is accepted: a name without a dot is local. */
export const AI_URL = `http://${HOST}:${PORT}/v1`

export interface Release {
  tag_name: string
  name: string
  body: string
  html_url: string
  published_at: string
  prerelease: boolean
  draft: boolean
  assets: []
}

/**
 * Everything outside of ThingPrism, in the container of the browser tests. ThingPrism's own container
 * has no way to the internet (deploy/compose/compose.e2e.yaml), so what is not answered here is not
 * answered at all.
 */
export class StandIns {
  readonly ai = new AiService()
  readonly github = new GitHub()
  readonly mail = new MailServer()
  readonly proxy = new ProxyProvider(PORT)
  /** What the list of releases on GitHub says. */
  releases: Release[] = []
  private server: Server | null = null

  async start(): Promise<this> {
    this.server = createServer((req, res) => {
      const url = new URL(req.url ?? '/', 'http://stand-in')
      const via = this.proxy.userOf(req.socket.remotePort)
      const answer = async () => {
        if (await this.ai.handle(req, res, url, via)) return
        if (await this.github.handle(req, res, url)) return
        if (url.pathname === '/releases') return json(res, 200, this.releases)
        const exit = this.proxy.exitOf(via)
        if (url.pathname === '/exit' && exit) return json(res, 200, exit)
        json(res, 404, { message: 'Not Found' })
      }
      answer().catch(() => res.destroy())
    })
    await new Promise<void>((resolve, reject) => {
      this.server!.once('error', reject)
      this.server!.listen(PORT, '0.0.0.0', resolve)
    })
    await this.mail.start(SMTP_PORT)
    await this.proxy.start(PROXY_PORT)
    return this
  }

  async stop() {
    await this.proxy.stop()
    await this.mail.stop()
    this.server?.closeAllConnections()
    await new Promise<void>((resolve) => (this.server ? this.server.close(() => resolve()) : resolve()))
  }
}
