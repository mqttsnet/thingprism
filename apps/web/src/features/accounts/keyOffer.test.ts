import { describe, expect, it } from 'vitest'

import { readOffer } from './keyOffer'

const link = (query: string, fragment = '#key=sk-abc_123') => readOffer(`thingprism://add?${query}${fragment}`)
const SITE = 'url=https%3A%2F%2Fapi.example.com%2Fv1'

describe('a link that offers an API key', () => {
  it('says everything there is to fill in', () => {
    expect(link(`name=%E6%88%91%E7%9A%84%20Key&${SITE}&format=chat&model=gpt-5.5&model=deepseek-chat`)).toEqual({
      name: '我的 Key',
      address: 'https://api.example.com/v1',
      format: 'chat',
      models: ['gpt-5.5', 'deepseek-chat'],
      key: 'sk-abc_123',
    })
    expect(link(SITE)).toMatchObject({ name: '', format: 'auto', models: [] })
    // As New API fills in its own template.
    expect(link('name=ThingRoute&url=https%3A%2F%2Fthingroute.com&format=auto', '#key=sk-x')).toMatchObject({ address: 'https://thingroute.com' })
  })

  it('has nothing in it that is not known', () => {
    for (const query of [`${SITE}&proxy=x`, `${SITE}&command=rm`, `${SITE}&${SITE}`, `${SITE}&key=sk-1`]) expect(link(query)).toEqual({ problem: 'extra' })
    expect(link(SITE, '#key=sk-1&proxy=x')).toEqual({ problem: 'extra' })
    expect(link(SITE, '#key=sk-1&key=sk-2')).toEqual({ problem: 'extra' })
  })

  it('leads to a host on the internet, by HTTPS', () => {
    const addresses = [
      '', 'x', 'http://api.example.com', 'ftp://api.example.com', 'https://localhost', 'https://127.0.0.1', 'https://192.168.1.2/v1', 'https://2130706433',
      'https://0x7f.1', 'https://[::1]', 'https://nas', 'https://nas.local', 'https://api.internal', 'https://u:p@api.example.com', 'https://api.example.com/?to=x',
      'https://api.example.com/#x', `https://${'a'.repeat(300)}.com`, 'https://169.254.169.254', 'https://api.example.com@127.0.0.1',
    ]
    for (const address of addresses) expect(link(`url=${encodeURIComponent(address)}`), address).toEqual({ problem: 'address' })
  })

  it('has a key, behind the #', () => {
    for (const fragment of ['', '#', '#key=', '#key=has%20space', '#key=%E4%B8%AD', `#key=${'a'.repeat(501)}`]) expect(link(SITE, fragment), fragment).toEqual({ problem: 'key' })
  })

  it('is whole, short, and shows all it says', () => {
    const wrong = [
      'thingprism://add', 'thingprism://add?', 'thingprism://addx?url=x#key=1', 'https://add?url=x#key=1', `thingprism://add?${SITE}#key=sk-1#x`,
      `thingprism://add?${SITE}&name=${'a'.repeat(4000)}#key=sk-1`,
    ]
    for (const text of wrong) expect('problem' in readOffer(text), text).toBe(true)
    expect(link(`${SITE}&format=telepathy`)).toEqual({ problem: 'broken' })
    expect(link(`${SITE}&name=${'a'.repeat(81)}`)).toEqual({ problem: 'broken' })
    expect(link(`${SITE}&name=abc%E2%80%AEdef`), 'text that turns around').toEqual({ problem: 'broken' })
    expect(link(`${SITE}&model=`)).toEqual({ problem: 'broken' })
    expect(link(`${SITE}&${'model=m&'.repeat(21)}`)).toEqual({ problem: 'broken' })
  })
})
