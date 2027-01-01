import { describe, expect, it } from 'vitest'

import '@/app/i18n'

import { labelText, lineText, reasonText } from './reasons'
import { REASONS_EN } from './reasons.en'
import { applyLanguage } from './text'

type Contract = Record<string, { params: string[]; text: string }>
const files = import.meta.glob<Contract>('../../../../../contracts/reasons.json', { eager: true, import: 'default' })
const contract = Object.values(files)[0]!
const values = (text: string) => [...new Set([...text.matchAll(/\{(\w+)\}/g)].map((m) => m[1]!))].sort()

describe("the server's reasons", () => {
  it('have English words for every code, and none for a code that is gone', () => {
    expect(Object.keys(contract).filter((code) => !(code in REASONS_EN))).toEqual([])
    expect(Object.keys(REASONS_EN).filter((code) => !(code in contract))).toEqual([])
  })

  it('use no value the server does not send', () => {
    const wrong = Object.entries(REASONS_EN).filter(([code, text]) => values(text).some((name) => !contract[code]?.params.includes(name)))
    expect(wrong.map(([code]) => code)).toEqual([])
  })

  it('are said in the interface language', () => {
    const reason = { code: 'low_week', text: '本周额度剩 4%，低于 5%', params: { left: 4, limit: 5 } }
    expect(reasonText(reason)).toBe('本周额度剩 4%，低于 5%')
    applyLanguage('en')
    expect(reasonText(reason)).toBe('4% of the week left, below 5%')
  })

  it("fall back to the server's text for a new code or a missing value", () => {
    applyLanguage('en')
    expect(reasonText({ code: 'from_a_newer_server', text: '新的原因' })).toBe('新的原因')
    expect(reasonText({ code: 'low_week', text: '本周额度快用完了', params: {} })).toBe('本周额度快用完了')
    expect(reasonText(null)).toBe('')
  })

  it('translate a value that is a code itself, and leave a name that only looks like one', () => {
    const reason = { code: 'device_offline', text: contract.device_offline!.text.replace('{name}', '这台服务器'), params: { name: '@this_server' } }
    applyLanguage('zh-CN')
    expect(reasonText(reason)).toBe(reason.text)
    applyLanguage('en')
    expect(reasonText(reason)).toContain('This server')
    expect([labelText('@this_server'), labelText('@home'), labelText('mac')]).toEqual(['This server', '@home', 'mac'])
    expect([labelText('Codex · @this_server'), labelText('me@this_server')], 'what a tool is connected as').toEqual(['Codex · This server', 'me@this_server'])
  })

  it("say a moment in the reader's zone, in every language", () => {
    const at = '2026-12-27T10:00:00+00:00'
    const reason = { code: 'note_back_at', text: `最早 ${at} 恢复`, params: { at } }
    expect(reasonText(reason)).not.toContain('T10:00')
    applyLanguage('en')
    expect(reasonText(reason)).toMatch(/^Back at (?!.*T10:00)/)
  })
})

describe('the line of a notification', () => {
  const now = new Date(2027, 0, 1, 14, 6)
  const at = (hours: number, minutes = 0) => new Date(2027, 0, 1, 14 + hours, 6 + minutes).toISOString()
  /** As the server sends it: the Chinese sentence with the values in it, a moment in UTC. */
  const line = (code: string, params: Record<string, string | number>) => ({
    code,
    params,
    text: contract[code]!.text.replace(/\{(\w+)\}/g, (_, name: string) => String(params[name])),
  })
  const both = (given: ReturnType<typeof line>, options?: { stays?: boolean }) =>
    (['zh-CN', 'en'] as const).map((language) => {
      applyLanguage(language)
      return lineText(given, now, options)
    })

  it('counts down to the moment something comes back', () => {
    const low = (when: string) => both(line('line_left_until', { left: 12, at: when }))
    expect(low(at(2, 14))).toEqual(['还剩 12%，2 小时 14 分后恢复', '12% left, resets in 2 h 14 min'])
    expect(low(at(0, 40))).toEqual(['还剩 12%，40 分钟后恢复', '12% left, resets in 40 min'])
    expect(low(at(3))).toEqual(['还剩 12%，3 小时后恢复', '12% left, resets in 3 h'])
    expect(low(at(0))).toEqual(['还剩 12%，马上恢复', '12% left, resets any moment'])
    expect(low(at(24 * 3))).toEqual(['还剩 12%，3 天后恢复', '12% left, resets in 3 days'])
    expect(low(at(-2)), 'what is over is not ahead').toEqual(['还剩 12%，12:06 恢复', '12% left, resets at 12:06'])
  })

  it('says the time itself where nothing can count', () => {
    const empty = (when: string) => both(line('line_pool_empty_until', { at: when }), { stays: true })
    expect(empty(at(2, 14))).toEqual(['账号都用完了，最早 16:20 恢复', 'All accounts are used up. The first one resets at 16:20'])
    expect(empty(at(24))).toEqual(['账号都用完了，最早明天 14:06 恢复', 'All accounts are used up. The first one resets tomorrow at 14:06'])
    expect(empty(at(24 * 9))[0]).toBe('账号都用完了，最早 1月10日恢复')
  })

  it('names countries, and roles, in the language of the reader', () => {
    expect(both(line('line_proxy_moved', { from_country: 'US', to_country: 'JP', count: 3 }))).toEqual([
      '出口从美国换到了日本，确认前 3 个账号先停着',
      'The exit moved from United States to Japan. Accounts on hold until you confirm: 3',
    ])
    const role = { ...line('line_role', { actor: '小林', role: '@role_viewer' }), text: '小林 把你的角色改成了只读' }
    expect(both(role)).toEqual(['小林 把你的角色改成了只读', '小林 changed your role to viewer'])
  })

  it('leaves names as they are, whatever is in them', () => {
    const named = line('line_switched_low', { before: '$& {after}', after: '个人' })
    expect(both(named)).toEqual(['「$& {after}」快用完，已换到「个人」', '“$& {after}” is running low, now using “个人”'])
  })
})
