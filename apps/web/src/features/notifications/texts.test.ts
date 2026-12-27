import { afterEach, beforeEach, describe, expect, it } from 'vitest'

import { i18n } from '@/app/i18n'

import type { ManagedAnnouncement } from './api'
import { audienceText, categoryText } from './texts'

const { t, te } = i18n.global
const translator = { t: (key: string, values?: Record<string, unknown>) => t(key, values ?? {}), te: (key: string) => te(key) }

function announcement(fields: Partial<ManagedAnnouncement>): ManagedAnnouncement {
  return { scope: 'workspace', min_role: null, user_ids: null, ...fields } as ManagedAnnouncement
}

describe('notification texts', () => {
  const detected = i18n.global.locale.value
  beforeEach(() => {
    i18n.global.locale.value = 'zh-CN'
  })
  afterEach(() => {
    i18n.global.locale.value = detected
  })

  it('name categories in the interface language', () => {
    const server = { key: 'member_joined', label: '有人通过邀请加入', description: '只发给管理员和所有者' }
    expect(categoryText(translator, server)).toEqual({ label: server.label, description: server.description })
    i18n.global.locale.value = 'en'
    expect(categoryText(translator, server)).toEqual({
      label: 'Someone joined through an invitation',
      description: 'Only for admins and owners',
    })
  })

  it("keep the server's name for a category the interface does not know", () => {
    i18n.global.locale.value = 'en'
    const later = { key: 'from_a_newer_server', label: '新的类别', description: '新版本的服务端才有' }
    expect(categoryText(translator, later)).toEqual({ label: '新的类别', description: '新版本的服务端才有' })
  })

  it('say who an announcement is for, as the server used to', () => {
    const names = { u1: 'Ann', u2: 'Bo', u3: 'Cy', u4: 'Di' }
    expect(audienceText(translator, announcement({ scope: 'system' }), names)).toBe('所有用户')
    expect(audienceText(translator, announcement({}), names)).toBe('全体成员')
    expect(audienceText(translator, announcement({ min_role: 'admin' }), names)).toBe('管理员及以上')
    expect(audienceText(translator, announcement({ user_ids: ['u2'] }), names)).toBe('指定成员：Bo')
    expect(audienceText(translator, announcement({ user_ids: ['u1', 'u2', 'u3', 'u4'] }), names)).toBe('指定成员：Ann、Bo、Cy 等 4 人')
    expect(audienceText(translator, announcement({ user_ids: ['u1', 'gone'] }), names)).toBe('指定成员：Ann 等 2 人')
    expect(audienceText(translator, announcement({ user_ids: ['gone'] }), {})).toBe('1 位指定成员')

    i18n.global.locale.value = 'en'
    expect(audienceText(translator, announcement({ min_role: 'member' }), names)).toBe('Member and above')
    expect(audienceText(translator, announcement({ user_ids: ['u1', 'u2'] }), names)).toBe('Members: Ann, Bo')
  })
})
