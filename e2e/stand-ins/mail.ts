import { createServer as createTcpServer, type Server as TcpServer, type Socket } from 'node:net'

export interface Mail {
  from: string
  to: string[]
  /** Headers and body as sent, after SMTP dot-unstuffing. */
  data: string
}

/** A plain SMTP server (no TLS, no login) that keeps every message it accepts. */
export class MailServer {
  readonly messages: Mail[] = []
  private server: TcpServer | null = null
  private sockets = new Set<Socket>()

  async start(port: number) {
    this.server = createTcpServer((socket) => this.session(socket))
    await new Promise<void>((resolve, reject) => {
      this.server!.once('error', reject)
      this.server!.listen(port, '0.0.0.0', resolve)
    })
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

  /** The text of the latest message to `address`. */
  textFor(address: string): string {
    return body(this.to(address).at(-1)!)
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
    say('220 e2e-runner ESMTP stand-in')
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

/** The text of a message, of its first part when it has several. */
function body(mail: Mail): string {
  const boundary = /boundary="([^"]+)"/.exec(mail.data)?.[1]
  const part = boundary ? mail.data.split(`--${boundary}`)[1]!.trimStart() : mail.data
  const split = part.indexOf('\r\n\r\n')
  const [head, raw] = [part.slice(0, split), part.slice(split + 4)]
  if (/^content-transfer-encoding: base64/im.test(head)) return Buffer.from(raw, 'base64').toString('utf8')
  const bytes = raw.replace(/=\r\n/g, '').replace(/=([0-9A-F]{2})/g, (_, hex: string) => String.fromCharCode(parseInt(hex, 16)))
  return Buffer.from(bytes, 'latin1').toString('utf8')
}
