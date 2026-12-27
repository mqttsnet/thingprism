import { createServer, type IncomingMessage, request, type Server } from 'node:http'
import { connect, type Socket } from 'node:net'

/** Where the outside world sees the traffic of one user of the proxy. The shape is ipinfo.io's. */
export interface Exit {
  ip: string
  city: string
  country: string
  org: string
  timezone: string
}

/**
 * A stand-in proxy provider, speaking HTTP with a user name and a password. Every user name has its
 * own exit, as residential providers do it. Whatever address it is asked for, it leads to the
 * stand-ins, and those can ask which user a connection belongs to.
 */
export class ProxyProvider {
  /** `host:port` of every destination it was asked for, with the user who asked. */
  readonly asked: { user: string; to: string }[] = []
  private readonly users = new Map<string, { password: string; exit: Exit; down: boolean }>()
  private readonly ports = new Map<number, string>()
  private server: Server | null = null
  private readonly sockets = new Set<Socket>()

  constructor(private readonly target: number) {}

  /** Opens an account at the provider (again), with its exit. */
  user(name: string, password: string, exit: Exit) {
    this.users.set(name, { password, exit, down: false })
  }

  /** The provider stops, or starts again, to serve this user. */
  setDown(name: string, down: boolean) {
    this.users.get(name)!.down = down
  }

  moveTo(name: string, exit: Exit) {
    this.users.get(name)!.exit = exit
  }

  exitOf(name: string | null): Exit | undefined {
    return name ? this.users.get(name)?.exit : undefined
  }

  /** The user whose connection arrives from this local port; null: not one of the proxy's. */
  userOf(port: number | undefined): string | null {
    return this.ports.get(port ?? 0) ?? null
  }

  async start(port: number) {
    this.server = createServer((req, res) => {
      const user = this.admit(req)
      if (typeof user === 'number') {
        res.writeHead(user, user === 407 ? { 'proxy-authenticate': 'Basic realm="stand-in"' } : {}).end()
        return
      }
      const url = new URL(req.url ?? '/', 'http://stand-in')
      this.asked.push({ user, to: `${url.hostname}:${url.port || 80}` })
      const headers = { ...req.headers }
      delete headers['proxy-authorization']
      const onward = request(
        { host: '127.0.0.1', port: this.target, method: req.method, path: url.pathname + url.search, headers, agent: false },
        (answer) => {
          res.writeHead(answer.statusCode ?? 502, answer.headers)
          answer.pipe(res)
        },
      )
      onward.on('socket', (socket) => this.remember(socket, user))
      onward.on('error', () => res.destroy())
      req.pipe(onward)
    })
    this.server.on('connect', (req: IncomingMessage, client: Socket, head: Buffer) => {
      client.on('error', () => client.destroy())
      const user = this.admit(req)
      if (typeof user === 'number') {
        client.end(`HTTP/1.1 ${user} Refused\r\n\r\n`)
        return
      }
      this.asked.push({ user, to: req.url ?? '' })
      const onward = connect(this.target, '127.0.0.1')
      this.remember(onward, user)
      onward.on('connect', () => {
        client.write('HTTP/1.1 200 Connection established\r\n\r\n')
        if (head.length) onward.write(head)
        onward.pipe(client)
        client.pipe(onward)
      })
      onward.on('error', () => client.destroy())
    })
    this.server.on('connection', (socket) => {
      this.sockets.add(socket)
      socket.on('close', () => this.sockets.delete(socket))
    })
    await new Promise<void>((resolve, reject) => {
      this.server!.once('error', reject)
      this.server!.listen(port, '0.0.0.0', resolve)
    })
  }

  async stop() {
    for (const socket of this.sockets) socket.destroy()
    await new Promise<void>((resolve) => (this.server ? this.server.close(() => resolve()) : resolve()))
  }

  /** The user, or the status to refuse with. */
  private admit(req: IncomingMessage): string | number {
    const given = Buffer.from((req.headers['proxy-authorization'] ?? '').replace(/^Basic /, ''), 'base64').toString('utf8')
    const name = given.slice(0, given.indexOf(':'))
    const user = this.users.get(name)
    if (!user || given.slice(name.length + 1) !== user.password) return 407
    return user.down ? 503 : name
  }

  private remember(socket: Socket, user: string) {
    const note = () => {
      const port = socket.localPort!
      this.ports.set(port, user)
      socket.once('close', () => this.ports.delete(port))
    }
    if (socket.connecting) socket.once('connect', note)
    else note()
  }
}
