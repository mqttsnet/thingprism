import type { ProxyIn } from './api'

export type ProxyKind = NonNullable<ProxyIn['kind']>

export interface ParsedLine {
  /** 1-based line number in the pasted text. */
  line: number
  text: string
  proxy?: ProxyIn
  error?: string
  /** The same type, address and user appeared on an earlier line. */
  duplicate?: boolean
}

const SCHEMES: Record<string, ProxyKind> = { http: 'http', https: 'https', socks: 'socks5', socks5: 'socks5', socks5h: 'socks5' }
const HOST = /^[A-Za-z0-9.\-:]+$/

/**
 * Reads one proxy from a line in any of the usual shapes:
 *
 *   host:port
 *   host:port:user:password
 *   user:password@host:port
 *   http://user:password@host:port     (http, https, socks5)
 *   host port user password            (spaces or tabs, as pasted from a spreadsheet)
 *
 * IPv6 hosts go in brackets: [2001:db8::1]:8080. A password may contain ":" or "@".
 */
export function parseProxy(text: string, defaultKind: ProxyKind = 'http'): { proxy: ProxyIn } | { error: string } {
  let rest = text.trim()
  let kind = defaultKind
  const scheme = /^([a-z0-9]+):\/\/(.*)$/i.exec(rest)
  if (scheme) {
    const known = SCHEMES[scheme[1]!.toLowerCase()]
    if (!known) return { error: `不认识的代理类型「${scheme[1]}」，支持 http、https、socks5` }
    kind = known
    rest = scheme[2]!.replace(/\/+$/, '')
  }

  const [host, port, username, password] = splitFields(rest)

  if (!host || !HOST.test(host)) return { error: '没有认出主机地址' }
  const portNumber = Number(port)
  if (!/^\d+$/.test(port) || portNumber < 1 || portNumber > 65535) return { error: '端口要是 1–65535 之间的数字' }
  if (kind === 'socks5' && (username || password)) return { error: '浏览器不支持带用户名密码的 SOCKS5 代理，请改用 HTTP' }
  const name = `${host}:${portNumber}${username ? ` · ${username}` : ''}`.slice(0, 80)
  return {
    proxy: { name, kind, host, port: portNumber, username: username || null, password: password || null, tags: [] },
  }
}

/** `[host, port, username, password]` from a line without its scheme. */
function splitFields(rest: string): [string, string, string, string] {
  const at = rest.lastIndexOf('@')
  if (at > 0) {
    const credentials = rest.slice(0, at)
    const colon = credentials.indexOf(':')
    const [host, port] = splitAddress(rest.slice(at + 1))
    return [host, port, colon < 0 ? credentials : credentials.slice(0, colon), colon < 0 ? '' : credentials.slice(colon + 1)]
  }
  if (/\s/.test(rest)) {
    const [host = '', port = '', username = '', password = ''] = rest.split(/\s+/)
    return [host, port, username, password]
  }
  if (rest.startsWith('[')) {
    const end = rest.indexOf(']')
    const parts = rest.slice(end + 1).replace(/^:/, '').split(':')
    return [end > 0 ? rest.slice(1, end) : '', parts[0] ?? '', parts[1] ?? '', parts.slice(2).join(':')]
  }
  const parts = rest.split(':')
  return [parts[0] ?? '', parts[1] ?? '', parts[2] ?? '', parts.slice(3).join(':')]
}

function splitAddress(address: string): [string, string] {
  if (address.startsWith('[')) {
    const end = address.indexOf(']')
    return [address.slice(1, Math.max(end, 1)), address.slice(end + 2)]
  }
  const colon = address.lastIndexOf(':')
  return colon < 0 ? [address, ''] : [address.slice(0, colon), address.slice(colon + 1)]
}

/** Every non-blank line that is not a `#` comment, parsed; repeats of an earlier proxy are marked. */
export function parseProxyLines(text: string, defaultKind: ProxyKind = 'http'): ParsedLine[] {
  const seen = new Set<string>()
  const out: ParsedLine[] = []
  text.split(/\r?\n/).forEach((raw, index) => {
    const line = raw.trim()
    if (!line || line.startsWith('#')) return
    const parsed = parseProxy(line, defaultKind)
    if ('error' in parsed) {
      out.push({ line: index + 1, text: line, error: parsed.error })
      return
    }
    const p = parsed.proxy
    const key = [p.kind, p.host.toLowerCase(), p.port, p.username ?? ''].join('|')
    out.push({ line: index + 1, text: line, proxy: p, duplicate: seen.has(key) || undefined })
    seen.add(key)
  })
  return out
}
