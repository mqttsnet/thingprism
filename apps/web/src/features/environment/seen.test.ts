import { beforeAll, describe, expect, it } from 'vitest'

import { i18n } from '@/app/i18n'

import type { Environment } from './api'
import { seenLines, shortRenderer } from './seen'

const NOW = new Date('2026-12-28T00:00:00Z')
const environment = (more: Partial<Environment> = {}) =>
  ({
    used_timezone: 'America/New_York',
    used_locale: 'en-US',
    geolocation: 'deny',
    webrtc_proxy_only: true,
    applies: { timezone: true, locale: true, webrtc: true, geolocation: true, local: true, window: true, signed_in: false },
    check: null,
    ...more,
  }) as Environment

const seen = { exit_ip: '203.0.113.7', timezone: 'America/New_York', locale: 'en-US', dates: 'en', webrtc: true, system: 'macOS 27', browser: 'Chrome 159', webgl_renderer: null, webgl_hash: null, canvas_hash: '4EF8CB89', at: '' }
const check = (more: object, differs: string[] = []) => ({ state: 'done', reason: null, seen: { ...seen, ...more }, differs, checked_at: '' }) as unknown as Environment['check']
const of = (lines: ReturnType<typeof seenLines>, key: string) => lines.find((l) => l.key === key)

beforeAll(() => {
  i18n.global.locale.value = 'zh-CN'
})

describe('what a website sees', () => {
  it('is not called good before anybody has looked', () => {
    const lines = seenLines(environment(), '203.0.113.7', true, NOW)
    expect(lines.every((l) => l.good === null)).toBe(true)
    expect(of(lines, 'exit')?.value).toBe('203.0.113.7')
    expect(of(lines, 'canvas')).toBeUndefined()
    expect(of(lines, 'webrtc')?.value).toBe('只走代理')
  })

  it('names what a check saw otherwise', () => {
    const lines = seenLines(environment({ check: check({ locale: 'zh-CN', webrtc: false }, ['locale', 'webrtc']) }), null, true, NOW)
    expect([of(lines, 'exit')?.good, of(lines, 'timezone')?.good, of(lines, 'locale')?.good, of(lines, 'webrtc')?.good]).toEqual([true, true, false, false])
    expect(of(lines, 'canvas')?.value).toBe('4EF8CB89')
  })

  it('names the language of dates when only that one is another', () => {
    const lines = seenLines(environment({ check: check({ dates: 'zh-CN' }, ['dates']) }), null, true, NOW)
    expect(of(lines, 'locale')).toMatchObject({ good: false, value: '英语（美国） · 日期和数字用中文（中国）' })
  })

  it('promises nothing the window cannot do', () => {
    const applies = { ...environment().applies, timezone: false }
    expect(of(seenLines(environment({ applies }), null, true, NOW), 'timezone')?.value).toBe('跟随这台电脑')
  })

  it('says what a check could not read', () => {
    const lines = seenLines(environment({ check: check({ webrtc: null, canvas_hash: null, webgl_hash: null, webgl_renderer: null }) }), null, true, NOW)
    expect(['webrtc', 'canvas', 'webgl'].map((key) => of(lines, key))).toMatchObject(Array(3).fill({ value: '未知', good: null }))
  })

  it('does not call an unknown exit another one', () => {
    expect(of(seenLines(environment({ check: check({ exit_ip: null }) }), null, true, NOW), 'exit')).toMatchObject({ good: null })
  })
})

describe('the name of a graphics chip', () => {
  it('is the part people know', () => {
    expect(shortRenderer('ANGLE (Apple, ANGLE Metal Renderer: Apple M6, Unspecified Version)')).toBe('Apple M6')
    expect(shortRenderer('ANGLE (NVIDIA, NVIDIA GeForce RTX 4070 Direct3D11 vs_5_0 ps_5_0, D3D11)')).toBe('NVIDIA GeForce RTX 4070')
    expect(shortRenderer('Mali-G78')).toBe('Mali-G78')
  })
})
