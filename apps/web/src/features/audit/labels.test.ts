import { describe, expect, it } from 'vitest'

import { applyLanguage, i18n } from '@/shared/i18n/text'

import { actionText, detailTexts } from './labels'

const files = import.meta.glob<string>('../../../../../server/src/thingprism/modules/audit/schemas.py', { eager: true, query: '?raw', import: 'default' })
/** Those of a workspace; what concerns a person or the installation is listed under 安全. */
const actions = [...Object.values(files)[0]!.matchAll(/^ {4}"([a-z_]+\.[a-z_]+)": "/gm)].map((m) => m[1]!).filter((a) => !/^(auth|admin|system|sync)\./.test(a))

describe('operation texts', () => {
  it('exist in both languages for everything the server writes down', () => {
    expect(actions.length).toBeGreaterThan(50)
    for (const language of ['zh-CN', 'en'] as const) {
      expect(actions.filter((a) => !i18n.global.te(`audit.actions.${a.replace('.', '_')}`, language))).toEqual([])
    }
  })

  it('names an action in the interface language', () => {
    const event = { action: 'member.invited', action_label: '邀请成员' }
    expect(actionText(event)).toBe('邀请成员')
    applyLanguage('en')
    expect(actionText(event)).toBe('Invited a member')
  })

  it('keeps the words of the server for an action of an older version', () => {
    expect(actionText({ action: 'works.created', action_label: '旧版操作（works.created）' })).toBe('旧版操作（works.created）')
  })

  it('says what a role changed to, and leaves out what it does not know', () => {
    expect(detailTexts({ details: { from: 'member', to: 'admin' } })).toEqual(['从成员改为管理员'])
    expect(detailTexts({ details: { from: 'us1', to: 'us2', secret: 'x' } })).toEqual([])
    expect(detailTexts({ details: { count: 3 } })).toEqual(['3 个'])
  })
})
