import { afterEach, beforeEach, describe, expect, it } from 'vitest'

import { i18n } from '@/app/i18n'

import type { ManagedAnnouncement } from './api'
import { audienceText, detailOf, titleOf } from './texts'

const { t } = i18n.global
const translator = { t: (key: string, values?: Record<string, unknown>) => t(key, values ?? {}) }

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

  it('say what happened in the language of the reader', () => {
    const reason = { code: 'todo_waiting', text: '「商城」等你批准', params: { name: '商城' } }
    const item = { title: reason.text, title_reason: reason, detail: '写于旧版本', detail_reason: null }
    expect([titleOf(item), detailOf(item)]).toEqual(['「商城」等你批准', '写于旧版本'])
    i18n.global.locale.value = 'en'
    expect([titleOf(item), detailOf(item)]).toEqual(['“商城” waits for your approval', '写于旧版本'])
  })
})
