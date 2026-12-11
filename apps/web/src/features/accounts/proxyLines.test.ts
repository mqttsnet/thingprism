import { describe, expect, it } from 'vitest'

import { parseProxy, parseProxyLines } from './proxyLines'

function proxy(text: string, kind?: 'http' | 'https' | 'socks5') {
  const parsed = parseProxy(text, kind)
  if ('error' in parsed) throw new Error(parsed.error)
  const { kind: k, host, port, username, password } = parsed.proxy
  return { kind: k, host, port, username, password }
}

describe('pasted proxies', () => {
  it('reads the usual shapes', () => {
    expect(proxy('203.0.113.7:8080')).toEqual({ kind: 'http', host: '203.0.113.7', port: 8080, username: null, password: null })
    expect(proxy('proxy.example:8000:u1:p:1')).toEqual({ kind: 'http', host: 'proxy.example', port: 8000, username: 'u1', password: 'p:1' })
    expect(proxy('u1:p@ss@proxy.example:8000')).toEqual({ kind: 'http', host: 'proxy.example', port: 8000, username: 'u1', password: 'p@ss' })
    expect(proxy('https://u1:p1@proxy.example:443/')).toEqual({ kind: 'https', host: 'proxy.example', port: 443, username: 'u1', password: 'p1' })
    expect(proxy('socks5h://198.51.100.2:1080')).toEqual({ kind: 'socks5', host: '198.51.100.2', port: 1080, username: null, password: null })
    expect(proxy('proxy.example\t8000\tu1\tp1')).toEqual({ kind: 'http', host: 'proxy.example', port: 8000, username: 'u1', password: 'p1' })
    expect(proxy('[2001:db8::1]:8080:u1:p1')).toEqual({ kind: 'http', host: '2001:db8::1', port: 8080, username: 'u1', password: 'p1' })
    expect(proxy('u1:p1@[2001:db8::1]:8080')).toEqual({ kind: 'http', host: '2001:db8::1', port: 8080, username: 'u1', password: 'p1' })
    expect(proxy('198.51.100.2:1080', 'socks5').kind).toBe('socks5')
    expect(proxy('socks5://u:p@198.51.100.2:1080')).toEqual({ kind: 'socks5', host: '198.51.100.2', port: 1080, username: 'u', password: 'p' })
    expect(proxy('198.51.100.2:1080:u:p', 'socks5')).toEqual({ kind: 'socks5', host: '198.51.100.2', port: 1080, username: 'u', password: 'p' })
  })

  it('says what is wrong with a line', () => {
    expect(parseProxy('proxy.example')).toEqual({ error: '端口要是 1–65535 之间的数字' })
    expect(parseProxy('proxy.example:99999')).toEqual({ error: '端口要是 1–65535 之间的数字' })
    expect(parseProxy('ftp://proxy.example:21')).toEqual({ error: '不认识的代理类型「ftp」，支持 http、https、socks5' })
    expect(parseProxy('bad_host:80')).toEqual({ error: '没有认出主机地址' })
  })

  it('skips blanks and comments, numbers lines and marks repeats', () => {
    const lines = parseProxyLines('# 上海\n203.0.113.7:8080\n\n203.0.113.7:8080\nPROXY.example:8000:u1:p1\nproxy.example:8000:u2:p2\nnope')
    expect(lines.map((l) => [l.line, !!l.proxy, !!l.duplicate, l.error ?? ''])).toEqual([
      [2, true, false, ''],
      [4, true, true, ''],
      [5, true, false, ''],
      [6, true, false, ''],
      [7, false, false, '端口要是 1–65535 之间的数字'],
    ])
    expect(lines[2]!.proxy!.name).toBe('PROXY.example:8000 · u1')
  })
})
