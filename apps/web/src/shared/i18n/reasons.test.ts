import { describe, expect, it } from 'vitest'

import '@/app/i18n'

import { labelText, reasonText } from './reasons'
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
  })

  it("say a moment in the reader's zone, in every language", () => {
    const at = '2026-12-27T10:00:00+00:00'
    const reason = { code: 'note_back_at', text: `最早 ${at} 恢复`, params: { at } }
    expect(reasonText(reason)).not.toContain('T10:00')
    applyLanguage('en')
    expect(reasonText(reason)).toMatch(/^Back at (?!.*T10:00)/)
  })
})
